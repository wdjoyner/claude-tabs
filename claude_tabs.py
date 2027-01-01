#!/usr/bin/env python3
"""
claude_tabs.py -- a small Claude-only browser.

Layout:  one chat-list pane on the left, tabbed chats on the right.
         Each tab is labeled "<model> · <chat title>".

Install: pip install PyQt6 PyQt6-WebEngine
Run:     python claude_tabs.py

Works on macOS and Linux. Sign in with the email-link option; Google
sign-in often refuses embedded browsers.
"""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys

from PyQt6.QtCore import QSettings, QTimer, QUrl
from PyQt6.QtGui import QAction, QDesktopServices, QKeySequence
from PyQt6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QMainWindow, QSplitter, QTabWidget, QToolBar,
)

# ---------------------------------------------------------------- settings
HOME_URL = "https://claude.ai/new"          # what a new tab opens
SIDEBAR_URL = "https://claude.ai/recents"   # the chat list shown on the left
SIDEBAR_WIDTH = 340                         # pixels
ALLOWED_HOSTS = ("claude.ai", "claude.com", "anthropic.com")
MAX_LABEL = 44                              # characters in a tab label
POLL_MS = 2500                              # how often tab labels refresh

# If the model name stops showing in tab labels, claude.ai's page layout
# changed: update the selector or the list of model families below.
MODEL_JS = r"""
(function () {
  const families = /(Fable|Mythos|Opus|Sonnet|Haiku)\s*[0-9.]*/i;
  const direct = document.querySelector('[data-testid="model-selector-dropdown"]');
  if (direct) {
    const m = (direct.innerText || "").match(families);
    if (m) return m[0].trim();
  }
  const buttons = document.querySelectorAll('button[aria-haspopup], button');
  for (const b of buttons) {
    const text = (b.innerText || "").trim();
    if (text.length > 0 && text.length < 40) {
      const m = text.match(families);
      if (m) return m[0].trim();
    }
  }
  return "";
})();
"""

# Picks a model from the page's model menu. WANTED is replaced by the name.
SELECT_JS = r"""
(function (want) {
  const families = /(Fable|Mythos|Opus|Sonnet|Haiku)\s*[0-9.]*/i;
  let trigger = document.querySelector('[data-testid="model-selector-dropdown"]');
  if (!trigger) {
    trigger = Array.from(document.querySelectorAll('button')).find(function (b) {
      const text = (b.innerText || "").trim();
      return text.length > 0 && text.length < 40 && families.test(text);
    });
  }
  if (!trigger) return "no model button";
  const items = function () {
    return Array.from(document.querySelectorAll(
      '[role="menuitem"], [role="menuitemradio"], [role="option"]'));
  };
  const press = function (type) {
    trigger.dispatchEvent(new PointerEvent(type,
      {bubbles: true, cancelable: true, button: 0, pointerType: "mouse"}));
  };
  press("pointerdown"); press("pointerup");
  setTimeout(function () {
    if (items().length === 0) trigger.click();
    setTimeout(function () {
      const hit = items().find(function (i) { return (i.innerText || "").includes(want); });
      if (hit) { hit.click(); return; }
      document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
    }, 350);
  }, 350);
  return "tried";
})(WANTED);
"""
SELECT_TRIES = 3   # how often a new chat tries to switch to the wanted model

# On Linux under Wayland, text copied in the page may never reach the desktop's
# clipboard. There, this script runs in every page and reports what the page
# copies (a copy button, Ctrl+C, the right-click menu); the program then hands
# the text to the desktop's own clipboard command, wl-copy. TOKEN is replaced
# by a mark that is new each time the program starts.
COPY_JS = r"""
(function () {
  if (window.__claudeTabsCopy) return;
  window.__claudeTabsCopy = true;
  const log = console.log.bind(console);
  const report = (text) => {
    if (typeof text === "string" && text.length) log("TOKEN" + JSON.stringify(text));
  };
  const clip = navigator.clipboard;
  if (clip && clip.writeText) {
    const writeText = clip.writeText.bind(clip);
    clip.writeText = (text) => {
      report(String(text));
      return writeText(text).catch(() => undefined);
    };
  }
  if (clip && clip.write) {
    const write = clip.write.bind(clip);
    clip.write = (items) => {
      try {
        for (const item of items) {
          if (item.types.includes("text/plain")) {
            item.getType("text/plain").then((blob) => blob.text()).then(report);
            break;
          }
        }
      } catch (e) {}
      return write(items).catch(() => undefined);
    };
  }
  const selected = () => {
    const el = document.activeElement;
    if (el && typeof el.value === "string" && typeof el.selectionStart === "number") {
      return el.value.substring(el.selectionStart, el.selectionEnd);
    }
    return String(window.getSelection() || "");
  };
  const onCopy = (event) => {
    const text = selected();   // read now: a cut removes the selection
    setTimeout(() => {
      // A page that fills the clipboard itself says so here.
      let own = "";
      try { own = event.clipboardData.getData("text/plain"); } catch (e) {}
      report(own || text);
    }, 0);
  };
  document.addEventListener("copy", onCopy, true);
  document.addEventListener("cut", onCopy, true);
})();
"""
# -------------------------------------------------------------------------


def model_id(name: str) -> str:
    """'Sonnet 5.6' -> 'claude-sonnet-5-6' (a guess at claude.ai's model id)."""
    return "claude-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def is_allowed(url: QUrl) -> bool:
    host = url.host().lower()
    return any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def note(text: str) -> None:
    """Print a line for the terminal (seen with ./claude-tabs.sh --fg)."""
    print("[claude-tabs] " + text, file=sys.stderr, flush=True)


def on_wayland() -> bool:
    """True on a Linux desktop that runs Wayland (and the program was not told to use X11)."""
    if not sys.platform.startswith("linux"):
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").startswith("xcb"):
        return False
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def is_chat(url: QUrl) -> bool:
    return is_allowed(url) and url.path().startswith("/chat/")


class QuietPage(QWebEnginePage):
    """A page that keeps the web page's own warnings out of the terminal."""

    copy_mark = None   # set on Wayland: the start of a line from COPY_JS
    copy_warned = False

    def javaScriptConsoleMessage(self, level, message, line, source):
        mark = QuietPage.copy_mark
        if mark and message.startswith(mark):
            try:
                text = json.loads(message[len(mark):])
            except ValueError:
                return
            if isinstance(text, str):
                desktop_copy(text)


def desktop_copy(text: str) -> None:
    """Put text on the Wayland desktop's clipboard with wl-copy."""
    tool = shutil.which("wl-copy")
    if not tool:
        if not QuietPage.copy_warned:
            QuietPage.copy_warned = True
            note("Copying needs wl-copy here. Install it with:  sudo apt install wl-clipboard")
        return
    try:
        subprocess.run(
            [tool, "--type", "text/plain;charset=utf-8"], input=text.encode("utf-8"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        note(f"wl-copy failed: {error}")


class ClaudePage(QuietPage):
    """A page that stays on Claude; other links go to the system browser."""

    def __init__(self, profile, window):
        super().__init__(profile, window)
        self.window_ref = window
        self.featurePermissionRequested.connect(self._grant)

    def _grant(self, origin, feature):
        if is_allowed(origin):
            self.setFeaturePermission(
                origin, feature, QWebEnginePage.PermissionPolicy.PermissionGrantedByUser
            )

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame or is_allowed(url) or url.scheme() in ("about", "blob", "data"):
            return True
        ok = QDesktopServices.openUrl(url)
        note(f"link sent to your browser ({'ok' if ok else 'FAILED'}): {url.toString()}")
        return False

    def createWindow(self, _window_type):
        # Links that want a new window: Claude links open a tab here,
        # everything else opens in the system browser.
        note("the page asked for a new window")
        temp = QuietPage(self.profile(), self)

        def route(url, page=temp):
            if url.isEmpty():
                return
            if is_allowed(url):
                note(f"new window opened as a tab: {url.toString()}")
                self.window_ref.open_tab(url)
            else:
                ok = QDesktopServices.openUrl(url)
                note(f"new window sent to your browser ({'ok' if ok else 'FAILED'}): {url.toString()}")
            page.deleteLater()

        temp.urlChanged.connect(route)
        return temp


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Claude")
        self.resize(1400, 900)
        self.store = QSettings("claude-tabs", "claude-tabs")
        self.models = {}  # view -> last model name seen
        self.wanted = {}  # view -> [model name a new chat should use, tries left]

        # One persistent profile, so the sign-in survives restarts.
        self.profile = QWebEngineProfile("claude-tabs", self)
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        agent = re.sub(r"\s*QtWebEngine/\S+", "", self.profile.httpUserAgent())
        self.profile.setHttpUserAgent(agent)
        self.profile.downloadRequested.connect(self.save_download)
        for attr in (
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard,
            QWebEngineSettings.WebAttribute.JavascriptCanPaste,
        ):
            self.profile.settings().setAttribute(attr, True)
        if on_wayland():
            self.install_copy_helper()

        # Left: the chat list. Clicking a chat shows it in the current tab.
        self.sidebar = QWebEngineView()
        self.sidebar.setPage(ClaudePage(self.profile, self))
        self.sidebar.urlChanged.connect(self.sidebar_moved)
        self.sidebar.setUrl(QUrl(SIDEBAR_URL))

        # Right: the tabs.
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self.refresh_window_title())

        splitter = QSplitter()
        splitter.addWidget(self.sidebar)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([SIDEBAR_WIDTH, 1400 - SIDEBAR_WIDTH])
        self.setCentralWidget(splitter)

        self.build_toolbar()

        saved = self.store.value("tabs", [], type=list)
        for address in saved or [HOME_URL]:
            self.open_tab(QUrl(address), reuse=False)
        self.tabs.setCurrentIndex(int(self.store.value("current", 0)))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_models)
        self.timer.start(POLL_MS)

    # ------------------------------------------------------------ copying
    def install_copy_helper(self):
        """Have every page report what it copies, for desktop_copy (Wayland only)."""
        QuietPage.copy_mark = "claude-tabs-copy-" + secrets.token_hex(8) + ":"
        script = QWebEngineScript()
        script.setName("claude-tabs-copy")
        script.setSourceCode(COPY_JS.replace("TOKEN", QuietPage.copy_mark))
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(True)
        self.profile.scripts().insert(script)
        if not shutil.which("wl-copy"):
            QuietPage.copy_warned = True
            note("Copying needs wl-copy here. Install it with:  sudo apt install wl-clipboard")

    # ---------------------------------------------------------- downloads
    def save_download(self, item):
        """Ask where to save a download, starting in the folder used last."""
        folder = self.store.value("download_dir", "", type=str)
        if not folder or not os.path.isdir(folder):
            folder = item.downloadDirectory()
        suggested = os.path.join(folder, item.downloadFileName())
        path, _filter = QFileDialog.getSaveFileName(self, "Save As", suggested)
        if not path:
            item.cancel()
            return
        item.setDownloadDirectory(os.path.dirname(path))
        item.setDownloadFileName(os.path.basename(path))
        self.store.setValue("download_dir", os.path.dirname(path))
        item.accept()

    # ------------------------------------------------------------ toolbar
    def build_toolbar(self):
        bar = QToolBar("Main")
        bar.setMovable(False)
        self.addToolBar(bar)

        def add(text, shortcut, handler):
            action = QAction(text, self)
            action.setShortcut(shortcut)
            action.triggered.connect(handler)
            bar.addAction(action)

        add("New chat", QKeySequence.StandardKey.AddTab, self.new_chat)
        add("Close tab", QKeySequence.StandardKey.Close, lambda: self.close_tab(self.tabs.currentIndex()))
        add("Reload", QKeySequence.StandardKey.Refresh, self.reload_current)
        add("Refresh list", QKeySequence("Ctrl+L"), self.refresh_list)

    def new_chat(self, _checked=False, in_current_tab=False):
        """Start a new chat with the current tab's model.

        The toolbar button and Cmd/Ctrl-T open it in a new tab; the chat
        list pane's own "+ New" button reuses the current tab, as on the site.
        """
        current = self.tabs.currentWidget()
        model = self.models.get(current, "")
        url = QUrl(HOME_URL)
        if model:
            url.setQuery("model=" + model_id(model))
        if in_current_tab and current is not None:
            view = current
            view.setUrl(url)
        else:
            view = self.open_tab(url, reuse=False)
        if model:
            self.wanted[view] = [model, SELECT_TRIES]

    def refresh_list(self):
        """Reload the chat list pane, going back to the list if it wandered."""
        if self.sidebar.url() == QUrl(SIDEBAR_URL):
            self.sidebar.reload()
        else:
            self.sidebar.setUrl(QUrl(SIDEBAR_URL))

    def reload_current(self):
        view = self.tabs.currentWidget()
        if view:
            view.reload()

    # --------------------------------------------------------------- tabs
    def open_tab(self, url, reuse=True):
        if reuse:
            for i in range(self.tabs.count()):
                if self.tabs.widget(i).url().path() == url.path():
                    self.tabs.setCurrentIndex(i)
                    return self.tabs.widget(i)
        view = QWebEngineView()
        view.setPage(ClaudePage(self.profile, self))
        view.titleChanged.connect(lambda _t, v=view: self.relabel(v))
        view.setUrl(url)
        index = self.tabs.addTab(view, "New chat")
        self.tabs.setCurrentIndex(index)
        return view

    def show_chat(self, url):
        """A chat was clicked in the chat list: show it in the current tab,
        as a browser would. If it is already open in a tab, go to that tab."""
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).url().path() == url.path():
                self.tabs.setCurrentIndex(i)
                return
        current = self.tabs.currentWidget()
        if current is None:
            self.open_tab(url, reuse=False)
            return
        self.wanted.pop(current, None)
        current.setUrl(url)

    def close_tab(self, index):
        view = self.tabs.widget(index)
        if view is None:
            return
        self.tabs.removeTab(index)
        self.models.pop(view, None)
        self.wanted.pop(view, None)
        view.deleteLater()
        if self.tabs.count() == 0:
            self.open_tab(QUrl(HOME_URL), reuse=False)

    def sidebar_moved(self, url):
        # The chat list navigated to a chat or to a new chat: show it in the
        # current tab instead, and put the list back.
        if is_chat(url):
            self.show_chat(url)
        elif is_allowed(url) and url.path().rstrip("/") == "/new":
            self.new_chat(in_current_tab=True)  # the pane's own "+ New" button
        else:
            return
        QTimer.singleShot(0, lambda: self.sidebar.setUrl(QUrl(SIDEBAR_URL)))

    # ------------------------------------------------------------- labels
    def poll_models(self):
        for i in range(self.tabs.count()):
            view = self.tabs.widget(i)
            view.page().runJavaScript(MODEL_JS, 0, lambda name, v=view: self.got_model(v, name))

    def got_model(self, view, name):
        try:
            if self.tabs.indexOf(view) == -1:
                return
        except RuntimeError:  # the tab was closed before the answer came back
            return
        name = (name or "").strip()
        if name and view in self.wanted:
            want, tries = self.wanted[view]
            if name == want or tries <= 0:
                del self.wanted[view]
            else:
                self.wanted[view][1] = tries - 1
                view.page().runJavaScript(SELECT_JS.replace("WANTED", json.dumps(want)))
        if name and self.models.get(view) != name:
            self.models[view] = name
            self.relabel(view)

    def relabel(self, view):
        index = self.tabs.indexOf(view)
        if index == -1:
            return
        title = re.sub(r"\s*[-|–]\s*Claude\s*$", "", view.title() or "").strip()
        if not title or title.startswith("http") or title == "Claude":
            title = "New chat"
        model = self.models.get(view, "")
        full = f"{model} · {title}" if model else title
        short = full if len(full) <= MAX_LABEL else full[: MAX_LABEL - 1] + "…"
        self.tabs.setTabText(index, short)
        self.tabs.setTabToolTip(index, full)
        self.refresh_window_title()

    def refresh_window_title(self):
        index = self.tabs.currentIndex()
        tip = self.tabs.tabToolTip(index) if index >= 0 else ""
        self.setWindowTitle(f"{tip} — Claude" if tip else "Claude")

    # -------------------------------------------------------------- close
    def closeEvent(self, event):
        addresses = [self.tabs.widget(i).url().toString() for i in range(self.tabs.count())]
        self.store.setValue("tabs", addresses)
        self.store.setValue("current", self.tabs.currentIndex())
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Claude Tabs")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
