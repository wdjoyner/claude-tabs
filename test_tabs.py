"""Offline smoke tests. Run with python -m unittest test_tabs."""
import os
import sys
import unittest
from unittest.mock import patch

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import claude_tabs as c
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
            w.models[w.tabs.currentWidget()] = "Sonnet"
            w.new_chat(site=c.GPT)
            current = w.tabs.currentWidget()
            self.assertNotIn(current, w.wanted)
            self.assertIs(w.left.currentWidget(), w.sidebars[c.GPT])
            w.models[current] = "Thinking"
            w.new_chat()
            self.assertEqual(w.wanted[w.tabs.currentWidget()][0], "Thinking")
            chat = QUrl("https://chatgpt.com/c/123")
            w.sidebar_moved(w.left.currentWidget(), chat)
            self.assertEqual(w.tabs.currentWidget().url(), chat)
            w.tabs.setCurrentIndex(1)
            w.show_chat(chat)
            self.assertEqual(w.tabs.currentIndex(), 2)
            w.tabs.setCurrentIndex(0)
            self.assertIs(w.left.currentWidget(), w.sidebars[c.CLAUDE])
            w.close()
            self.assertEqual(settings["tabs"], [c.HOME[c.CLAUDE], c.HOME[c.GPT], chat.toString()])
            restored = c.MainWindow()
            self.assertEqual(restored.tabs.widget(2).url(), chat)
            self.assertEqual(restored.tabs.currentIndex(), 0)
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
          <button aria-label="Open sidebar" onclick="this.textContent='Open'">Closed</button>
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
        evaluate(c.OPEN_HISTORY_JS)
        evaluate(c.GPT_SELECT_JS.replace("WANTED", '"Thinking"'))
        QTest.qWait(2300)
        self.assertEqual(evaluate(c.GPT_MODEL_JS), "Thinking")
        self.assertEqual(evaluate("document.querySelector('button').innerText"), "Open")
        page.deleteLater()
        QTest.qWait(10)
