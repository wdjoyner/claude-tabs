#!/usr/bin/env python3
"""
claude_tabs.py -- a small Claude and ChatGPT browser.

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
    QStackedWidget, QPushButton,
    QApplication, QFileDialog, QMainWindow, QSplitter, QTabWidget, QToolBar,
)

from transfer import transfer

# ---------------------------------------------------------------- settings
CLAUDE, GPT = "Claude", "ChatGPT"
HOME = {CLAUDE: "https://claude.ai/new", GPT: "https://chatgpt.com/"}
LIST = {CLAUDE: "https://claude.ai/recents", GPT: HOME[GPT]}
SIDEBAR_WIDTH = 340
CLAUDE_HOSTS = ("claude.ai", "claude.com", "anthropic.com")
GPT_HOSTS = ("chatgpt.com", "auth.openai.com", "auth0.openai.com")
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
# Read only the visible picker. Use the same first-line comparison for
# menu entries, whose remaining lines often describe the model.
GPT_PICKER = r"""
function picker() {
  if (location.hostname !== "chatgpt.com") return null;
  const buttons = document.querySelectorAll(
    'button[data-testid*="model-switcher"], button[data-testid*="model-selector"], ' +
    'button[aria-label*="model" i][aria-haspopup], header button[aria-haspopup], ' +
    'form button[aria-haspopup]');
  for (const b of buttons) {
    if (!b.getClientRects().length) continue;
    const name = label(b);
    if (!name || name.length > 60 || name === "ChatGPT") continue;
    if (/model-(switcher|selector)/.test(b.dataset.testid || "") ||
        /^(GPT[- ]?\d|o\d|Instant\b|Thinking\b|Pro\b|Auto\b|Astra\b)/i.test(name))
      return b;
  }
  return null;
}
function label(b) {
  return (b.innerText || "").trim().split("\n")[0].replace(/^ChatGPT\s+/i, "").trim();
}
"""
GPT_MODEL_JS = "(function() {" + GPT_PICKER + """
  const b = picker();
  return b ? label(b) : "";
})();"""
GPT_SELECT_JS = "(function(want) {" + GPT_PICKER + """
  const b = picker();
  if (!b || b.getAttribute("aria-expanded") === "true" ||
      document.querySelector('[role="dialog"], [role="menu"]')) return;
  b.dispatchEvent(new PointerEvent("pointerdown", {bubbles:true, button:0, pointerType:"mouse"}));
  b.dispatchEvent(new PointerEvent("pointerup", {bubbles:true, button:0, pointerType:"mouse"}));
  setTimeout(() => {
    if (!document.querySelector('[role="menu"], [role="listbox"]')) b.click();
    setTimeout(() => {
      const menu = document.getElementById(b.getAttribute("aria-controls")) ||
                   document.querySelector('[role="menu"], [role="listbox"]');
      if (!menu) return;
      const options = menu.querySelectorAll('[role="menuitem"], [role="menuitemradio"], [role="option"]');
      const match = Array.from(options).find(i => label(i) === want && i.getClientRects().length);
      if (match) match.click();
      else menu.dispatchEvent(new KeyboardEvent("keydown", {key:"Escape", bubbles:true}));
    }, 350);
  }, 350);
})(WANTED);"""

# ChatGPT collapses history at phone widths. Open it once after hydration.
OPEN_HISTORY_JS = """
(function () {
  if (location.hostname !== "chatgpt.com") return;
  let tries = 20;
  const timer = setInterval(() => {
    if (--tries <= 0) clearInterval(timer);
    const button = document.querySelector(
      'button[data-testid="open-sidebar-button"], button[aria-label="Open sidebar" i]');
    if (button && button.getClientRects().length) {
      clearInterval(timer);
      button.click();
    }
  }, 300);
})();
"""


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


def service(url: QUrl):
    if url.scheme() != "https":
        return None
    host = url.host().lower()
    if host in GPT_HOSTS:
        return GPT
    if any(host == h or host.endswith("." + h) for h in CLAUDE_HOSTS):
        return CLAUDE
    return None


def restore_url(url):
    # Keep login redirects and their one-time parameters out of settings.
    if url.host() == "chatgpt.com" and service(url) == GPT and not url.path().startswith("/auth"):
        return url
    if url.host() == "claude.ai" and service(url) == CLAUDE and not url.path().startswith("/login"):
        return url
    return QUrl(HOME[service(url) or CLAUDE])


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
    if service(url) == GPT:
        return url.host() == "chatgpt.com" and bool(
            re.fullmatch(r"/(?:g/[^/]+/)?c/[^/]+/?", url.path()))
    return service(url) == CLAUDE and url.path().startswith("/chat/")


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


class ChatPage(QuietPage):
    """A page that stays on its service; other links go to the system browser."""

    def __init__(self, profile, window, site):
        super().__init__(profile, window)
        self.window_ref = window
        self.site = site
        self.featurePermissionRequested.connect(self._grant)
        self.newWindowRequested.connect(self.route_window)

    def _grant(self, origin, feature):
        if self.site == CLAUDE and service(origin) == CLAUDE:
            self.setFeaturePermission(
                origin, feature, QWebEnginePage.PermissionPolicy.PermissionGrantedByUser
            )

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame or service(url) == self.site or url.scheme() in ("about", "blob", "data"):
            return True
        ok = QDesktopServices.openUrl(url)
        note(f"link sent to your browser ({'ok' if ok else 'FAILED'}): {url.host()}")
        return False

    def route_window(self, request):
        # Preserve the original navigation, including any form submission.
        # Loading the URL in a temporary page first can consume a login link.
        url = request.requestedUrl()
        if service(url) == self.site:
            self.window_ref.open_tab(url, request=request)
        elif url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Claude Tabs")
        self.resize(1400, 900)
        self.store = QSettings("claude-tabs", "claude-tabs")
        self.models = {}  # view -> last model name seen
        self.wanted = {}  # view -> [model name a new chat should use, tries left]

        # One persistent profile, so the sign-in survives restarts.
        self.profile = QWebEngineProfile("claude-tabs", QApplication.instance())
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

        # Load each history pane only when first needed.
        self.left = QStackedWidget()
        self.sidebars = {}
        self.history_button = QPushButton("Load ChatGPT history after sign-in")
        self.history_button.clicked.connect(self.refresh_list)
        self.left.addWidget(self.history_button)

        # Right: the tabs.
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.sync_sidebar)

        splitter = QSplitter()
        splitter.addWidget(self.left)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([SIDEBAR_WIDTH, 1400 - SIDEBAR_WIDTH])
        self.setCentralWidget(splitter)

        self.build_toolbar()

        saved = self.store.value("tabs", [], type=list)
        for address in saved or [HOME[CLAUDE]]:
            self.open_tab(restore_url(QUrl(address)), reuse=False)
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

        add("New Claude", QKeySequence("Ctrl+Alt+C"), lambda: self.new_chat(site=CLAUDE))
        add("New ChatGPT", QKeySequence("Ctrl+Alt+G"), lambda: self.new_chat(site=GPT))
        new_tab = QAction(self)
        new_tab.setShortcut(QKeySequence.StandardKey.AddTab)
        new_tab.triggered.connect(self.new_chat)
        self.addAction(new_tab)
        add("Close tab", QKeySequence.StandardKey.Close, lambda: self.close_tab(self.tabs.currentIndex()))
        add("Reload", QKeySequence.StandardKey.Refresh, self.reload_current)
        add("Refresh list", QKeySequence("Ctrl+L"), self.refresh_list)
        add("Transfer…", QKeySequence("Ctrl+Shift+T"), lambda: transfer(self.tabs))

    def new_chat(self, _checked=False, in_current_tab=False, site=None):
        """Start a new chat with the current tab's model.

        The toolbar button and Cmd/Ctrl-T open it in a new tab; the chat
        list pane's own "+ New" button reuses the current tab, as on the site.
        """
        current = self.tabs.currentWidget()
        site = site or current.page().site
        model = self.models.get(current, "") if current and current.page().site == site else ""
        url = QUrl(HOME[site])
        if model and site == CLAUDE:
            url.setQuery("model=" + model_id(model))
        if in_current_tab and current is not None:
            view = current
            view.setUrl(url)
        else:
            view = self.open_tab(url, reuse=False)
        if model:
            self.wanted[view] = [model, SELECT_TRIES]

    def sync_sidebar(self, index, *, load_history=False):
        if index < 0:
            return
        site = self.tabs.widget(index).page().site
        # Both views share cookies. Avoid starting a second ChatGPT login
        # while the user is still authenticating in the right-hand tab.
        if site == GPT and site not in self.sidebars and not load_history:
            self.left.setCurrentWidget(self.history_button)
            self.refresh_window_title()
            return
        if site not in self.sidebars:
            pane = QWebEngineView()
            pane.setPage(ChatPage(self.profile, self, site))
            self.sidebars[site] = pane
            self.left.addWidget(pane)
            pane.urlChanged.connect(lambda url: self.sidebar_moved(pane, url))
            if site == GPT:
                pane.loadFinished.connect(lambda ok: ok and pane.page().runJavaScript(OPEN_HISTORY_JS))
            pane.setUrl(QUrl(LIST[site]))
        self.left.setCurrentWidget(self.sidebars[site])
        self.refresh_window_title()

    def refresh_list(self):
        pane = self.left.currentWidget()
        if pane is self.history_button:
            self.sync_sidebar(self.tabs.currentIndex(), load_history=True)
            return
        target = QUrl(LIST[pane.page().site])
        if pane.url() == target:
            pane.reload()
        else:
            pane.setUrl(target)

    def reload_current(self):
        view = self.tabs.currentWidget()
        if view:
            view.reload()

    # --------------------------------------------------------------- tabs
    def find_chat(self, url):
        flags = QUrl.UrlFormattingOption.RemoveQuery | QUrl.UrlFormattingOption.RemoveFragment
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).url().matches(url, flags):
                return i
        return -1

    def open_tab(self, url, reuse=True, request=None):
        index = self.find_chat(url) if reuse and is_chat(url) else -1
        if index >= 0:
            self.tabs.setCurrentIndex(index)
            return self.tabs.widget(index)
        view = QWebEngineView()
        page = ChatPage(self.profile, self, service(url))
        page.setParent(view)
        view.setPage(page)
        view.urlChanged.connect(lambda url: self.changed_url(view, url))
        view.titleChanged.connect(lambda _t, v=view: self.relabel(v))
        if request is None:
            view.setUrl(url)
        else:
            request.openIn(page)
        index = self.tabs.addTab(view, view.page().site)
        self.tabs.setCurrentIndex(index)
        return view

    def show_chat(self, url):
        """A chat was clicked in the chat list: show it in the current tab,
        as a browser would. If it is already open in a tab, go to that tab."""
        index = self.find_chat(url)
        if index >= 0:
            self.tabs.setCurrentIndex(index)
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
        site = view.page().site
        self.tabs.removeTab(index)
        self.models.pop(view, None)
        self.wanted.pop(view, None)
        view.deleteLater()
        if self.tabs.count() == 0:
            self.open_tab(QUrl(HOME[site]), reuse=False)

    def sidebar_moved(self, pane, url):
        site = pane.page().site
        if pane != self.left.currentWidget():
            return
        if is_chat(url):
            self.show_chat(url)
        elif site == CLAUDE and service(url) == CLAUDE and url.path().rstrip("/") == "/new":
            self.new_chat(in_current_tab=True)
        else:
            return
        QTimer.singleShot(0, lambda: pane.setUrl(QUrl(LIST[site])))

    def changed_url(self, view, url):
        self.models.pop(view, None)
        if is_chat(url) or url.host() in GPT_HOSTS[1:]:
            self.wanted.pop(view, None)
        self.relabel(view)

    # ------------------------------------------------------------- labels
    def poll_models(self):
        for i in range(self.tabs.count()):
            view = self.tabs.widget(i)
            script = GPT_MODEL_JS if view.page().site == GPT else MODEL_JS
            view.page().runJavaScript(script, 0, lambda name, v=view, u=view.url(): self.got_model(v, u, name))

    def got_model(self, view, url, name):
        try:
            if self.tabs.indexOf(view) == -1 or view.url() != url:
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
                script = GPT_SELECT_JS if view.page().site == GPT else SELECT_JS
                view.page().runJavaScript(script.replace("WANTED", json.dumps(want)))
        if name and self.models.get(view) != name:
            self.models[view] = name
            self.relabel(view)

    def relabel(self, view):
        index = self.tabs.indexOf(view)
        if index == -1:
            return
        site = view.page().site
        title = re.sub(rf"\s*[-|–]\s*{site}\s*$", "", view.title() or "").strip()
        title = re.sub(rf"^{site}\s*[-|–]\s*", "", title)
        if not title or title.startswith("http") or title == site:
            title = "New chat"
        model = self.models.get(view, "")
        full = f"{model} · {title}" if model else f"{site} · {title}"
        short = full if len(full) <= MAX_LABEL else full[: MAX_LABEL - 1] + "…"
        self.tabs.setTabText(index, short)
        self.tabs.setTabToolTip(index, full)
        self.refresh_window_title()

    def refresh_window_title(self):
        index = self.tabs.currentIndex()
        tip = self.tabs.tabToolTip(index) if index >= 0 else ""
        self.setWindowTitle(f"{tip} — {self.tabs.currentWidget().page().site}" if tip else "Claude Tabs")

    # -------------------------------------------------------------- close
    def closeEvent(self, event):
        addresses = []
        for i in range(self.tabs.count()):
            view = self.tabs.widget(i)
            url = view.url()
            addresses.append(restore_url(url).toString() if service(url) else HOME[view.page().site])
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
