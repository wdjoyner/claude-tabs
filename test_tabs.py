"""Offline smoke tests. Run with python -m unittest test_tabs."""
import os
import sys
import unittest
from unittest.mock import patch

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import claude_tabs as c
import transfer
from PyQt6.QtCore import QUrl, QEventLoop, QTimer
from PyQt6.QtTest import QTest

app = c.QApplication.instance() or c.QApplication(["test_tabs"])


class Tabs(unittest.TestCase):
    def test_routes(self):
        for path in ("/c/abc", "/g/g-demo/c/abc?model=x", "/g/g-p-123/c/abc"):
            self.assertTrue(c.is_chat(QUrl("https://chatgpt.com" + path)))
        self.assertTrue(c.is_chat(QUrl("https://claude.ai/chat/123")))
        for url in ("https://chatgpt.com.example.org/c/x", "http://chatgpt.com/c/x",
                    "https://auth.openai.com/c/x", "https://chatgpt.com/share/abc"):
            self.assertFalse(c.is_chat(QUrl(url)))
        self.assertEqual(c.restore_url(QUrl("https://auth.openai.com/login?state=secret")),
                         QUrl(c.HOME[c.GPT]))

    def test_mixed_tabs(self):
        # Isolate the test from saved credentials, settings and network.
        profile = c.QWebEngineProfile()
        settings = {}
        with patch.object(c, "QSettings") as store, patch.object(
                c, "QWebEngineProfile", return_value=profile) as profile_class, patch.object(
                c.QWebEngineView, "setUrl", lambda v, url: setattr(v, "target", url)), patch.object(
                c.QWebEngineView, "url", lambda v: v.target):
            profile_class.PersistentCookiesPolicy = type(profile).PersistentCookiesPolicy
            store.return_value.value.side_effect = lambda k, default, **kw: settings.get(k, default)
            store.return_value.setValue.side_effect = settings.__setitem__
            w = c.MainWindow()
            w.show()
            QTest.qWait(30)
            self.assertTrue(w.left.isHidden())
            self.assertIsNone(w.list_page)
            w.list_action.trigger()
            self.assertTrue(w.left.isVisible())
            w.centralWidget().moveSplitter(371, 1)
            width = w.left.width()
            self.assertEqual(w.list_width, width)
            w.models[w.tabs.currentWidget()] = "Sonnet"
            w.new_chat(site=c.GPT)
            current = w.tabs.currentWidget()
            self.assertNotIn(current, w.wanted)
            self.assertTrue(w.left.isHidden())
            self.assertFalse(w.list_action.isVisible())
            QTest.qWait(30)
            self.assertEqual(w.tabs.width(), w.centralWidget().width())
            w.sidebar_moved(QUrl("https://claude.ai/chat/ignored"))
            self.assertEqual(current.url(), QUrl(c.HOME[c.GPT]))
            w.models[current] = "Thinking"
            w.new_chat()
            self.assertEqual(w.wanted[w.tabs.currentWidget()][0], "Thinking")
            chat = QUrl("https://chatgpt.com/c/123")
            w.show_chat(chat)
            self.assertEqual(w.tabs.currentWidget().url(), chat)
            w.tabs.setCurrentIndex(1)
            w.show_chat(chat)
            self.assertEqual(w.tabs.currentIndex(), 2)
            w.tabs.setCurrentIndex(0)
            self.assertTrue(w.left.isVisible())
            QTest.qWait(30)
            self.assertEqual(w.left.width(), width)
            self.assertEqual(w.left.url(), QUrl(c.CLAUDE_LIST))
            w.close()
            self.assertEqual(settings["tabs"], [c.HOME[c.CLAUDE], c.HOME[c.GPT], chat.toString()])
            restored = c.MainWindow()
            self.assertEqual(restored.tabs.widget(2).url(), chat)
            self.assertEqual(restored.tabs.currentIndex(), 0)
            self.assertTrue(restored.list_action.isChecked())
            self.assertEqual(restored.list_width, width)
            restored.show()
            QTest.qWait(30)
            self.assertEqual(restored.left.width(), width)
            restored.list_action.trigger()
            restored.tabs.setCurrentIndex(1)
            restored.tabs.setCurrentIndex(0)
            self.assertTrue(restored.left.isHidden())
            self.assertTrue(restored.tabs.widget(1).page().newWindowRequested)
            request = unittest.mock.Mock()
            request.requestedUrl.return_value = QUrl("https://auth.openai.com/login")
            restored.tabs.widget(1).page().route_window(request)
            request.openIn.assert_called_once_with(restored.tabs.currentWidget().page())
            self.assertFalse(hasattr(restored.tabs.currentWidget(), "target"))
            restored.tabs.currentWidget().target = request.requestedUrl.return_value
            restored.close()
            QTest.qWait(10)
            for window in (w, restored):
                window.deleteLater()
            QTest.qWait(10)

    def test_picker(self):
        page = c.QWebEnginePage(c.QWebEngineProfile.defaultProfile(), app)
        view = c.QWebEngineView()
        view.setPage(page)
        view.show()
        loop = QEventLoop()
        page.loadFinished.connect(loop.quit)
        page.setHtml("""
          <button data-testid="model-switcher-dropdown-button" id="model"
            onclick="document.getElementById('options').setAttribute('role','menu')">ChatGPT Instant</button>
          <div id="options">
            <button role="menuitem" onclick="model.innerText='Wrong'">Thinking Pro</button>
            <button role="menuitem" onclick="model.innerText='Thinking'">Thinking<br>Details</button>
          </div>""", QUrl(c.HOME[c.GPT]))
        QTimer.singleShot(5000, loop.quit)
        loop.exec()

        def evaluate(script):
            results = []
            page.runJavaScript(script, 0, lambda result: (results.append(result), loop.quit()))
            QTimer.singleShot(3000, loop.quit)
            loop.exec()
            return results[0]

        self.assertEqual(evaluate(c.GPT_MODEL_JS), "Instant")
        evaluate(c.GPT_SELECT_JS.replace("WANTED", '"Thinking"'))
        QTest.qWait(2300)
        self.assertEqual(evaluate(c.GPT_MODEL_JS), "Thinking")
        page.deleteLater()
        QTest.qWait(10)


class Transfers(unittest.TestCase):
    def setUp(self):
        self.view = c.QWebEngineView()
        self.view.show()
        self.page = self.view.page()

    def tearDown(self):
        self.view.close()
        self.view.deleteLater()
        QTest.qWait(20)

    def load(self, site, html):
        self.url = QUrl(c.HOME[site])
        loop = QEventLoop()
        self.page.loadFinished.connect(loop.quit)
        self.page.setHtml(html, self.url)
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
        self.page.loadFinished.disconnect(loop.quit)

    def js(self, code, *args, url=None):
        result = []
        loop = QEventLoop()
        self.page.runJavaScript(transfer.script(code, url or self.url, *args), 1,
                                lambda value: (result.append(value), loop.quit()))
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        return result[0]

    def test_read(self):
        for site, user, bot in (
            (c.GPT, 'data-message-author-role="user"', 'data-message-author-role="assistant"'),
            (c.CLAUDE, 'data-testid="user-message"', 'class="font-claude-response"'),
        ):
            self.load(site, f"""<nav>Private history</nav><div id="q" {user}>Question</div>
                <div {bot}>First</div><div {bot}>Proof <span class="katex">
                <annotation encoding="application/x-tex">x^2</annotation><span>duplicate</span>
                </span><button>Copy</button></div><textarea>draft</textarea>""")
            self.js('(()=>window.getSelection().selectAllChildren(document.getElementById("q")))')
            self.assertEqual(self.js(transfer.READ), [
                "Question", "Proof $x^2$",
                f"User:\nQuestion\n\n{site}:\nFirst\n\n{site}:\nProof $x^2$"])

    def test_insert(self):
        text = 'A "quote" and <b>literal</b>\nσ(x) = 2x'
        for site, editor in (
            (c.GPT, '<textarea id="prompt-textarea"></textarea>'),
            (c.GPT, '<div id="prompt-textarea" contenteditable="true"><p><br></p></div>'),
            (c.CLAUDE, '<div class="ProseMirror" contenteditable="true"><p><br></p></div>'),
        ):
            self.load(site, '<form onsubmit="document.title=1;return false">' + editor + '</form>')
            self.assertIn("changed", self.js(transfer.INSERT, text, url=QUrl("https://claude.ai/chat/other")))
            self.assertEqual(self.js(transfer.INSERT, text), "ok")
            self.assertIn("draft", self.js(transfer.INSERT, "overwrite"))
            # Chromium uses a paragraph per line in rich text editors.
            self.assertEqual(self.js(r"""(() => {
                const e = document.activeElement;
                return e.value || Array.from(e.children, p => p.textContent).join("\n");
            })"""), text)
            self.assertNotEqual(self.page.title(), "1")

    def test_review(self):
        from PyQt6.QtWidgets import QDialogButtonBox, QComboBox
        d = transfer.Review(None, "Source", ["Selection", "Answer", "All"], ["Destination"])
        button = next(b for b in d.findChild(QDialogButtonBox).buttons() if b.text() == "Insert draft")
        self.assertFalse(button.isEnabled())
        d.target.setCurrentIndex(0)
        self.assertTrue(button.isEnabled())
        self.assertEqual(d.message(), "Selection")
        d.findChildren(QComboBox)[1].setCurrentIndex(1)
        d.instruction.setPlainText("Referee")
        self.assertEqual(d.message(), "Answer\n\nReferee")
        d.preview.clear()
        self.assertFalse(button.isEnabled())
        d.reject()

    def test_between_tabs(self):
        from PyQt6.QtWidgets import QTabWidget

        tabs = QTabWidget()
        other = c.QWebEngineView()
        tabs.addTab(self.view, "ChatGPT")
        tabs.addTab(other, "Claude")
        tabs.show()
        self.load(c.GPT, '<div data-message-author-role="assistant">Proof</div>')
        self.page = other.page()
        self.load(c.CLAUDE, '<div class="ProseMirror" contenteditable="true"></div>')

        def confirm(dialog):
            dialog.target.setCurrentIndex(0)
            dialog.instruction.setPlainText("Please check.")
            return 1

        with patch.object(transfer.Review, "exec", return_value=0):
            transfer.transfer(tabs)
            QTest.qWait(250)
            self.assertEqual(tabs.currentIndex(), 0)
            self.assertEqual(self.js("(()=>document.body.innerText)"), "")
        with patch.object(transfer.Review, "exec", confirm):
            transfer.transfer(tabs)
            QTest.qWait(400)
            self.assertEqual(tabs.currentIndex(), 1)
            self.assertIn("Please check.", self.js("(()=>document.body.innerText)"))
            self.assertIn("Proof", self.js("(()=>document.body.innerText)"))
            self.load(c.CLAUDE, '<div class="font-claude-response">Report</div>')
            self.page = self.view.page()
            self.load(c.GPT, '<textarea id="prompt-textarea"></textarea>')
            transfer.transfer(tabs)
            QTest.qWait(400)
            self.assertEqual(tabs.currentIndex(), 0)
            self.assertEqual(self.js("(()=>document.querySelector('textarea').value)"),
                             "Report\n\nPlease check.")
        self.view.setParent(None)
        tabs.close()
