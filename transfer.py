"""Explicit, one-shot transfers between open chat tabs."""

import json

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QMessageBox, QPlainTextEdit,
)


def chat_site(url):
    if url.scheme() != "https" or url.port(443) != 443:
        return None
    path = url.path()
    if url.host() == "claude.ai" and (path.startswith("/chat/") or path.rstrip("/") == "/new"):
        return "Claude"
    if url.host() == "chatgpt.com" and (path == "/" or path.startswith(("/c/", "/g/"))):
        return "ChatGPT"
    return None


# Read only rendered message containers. Do not fall back to the whole page,
# which may include unrelated titles, account details and unsent drafts.
READ = r"""
(function(expected) {
  if (location.href !== expected) return null;
  const gpt = location.hostname === "chatgpt.com";
  const user = gpt ? '[data-message-author-role="user"]' : '[data-testid="user-message"]';
  const bot = gpt ? '[data-message-author-role="assistant"]' :
      '[data-testid="assistant-message"], .font-claude-response';
  const turns = [];
  let last = "";
  for (const el of document.querySelectorAll(user + ',' + bot)) {
    if (!el.getClientRects().length || el.parentElement.closest(user + ',' + bot)) continue;
    const human = el.matches(user);
    const pieces = [];
    function read(node) {
      if (node.nodeType === Node.TEXT_NODE) {
        pieces.push(node.data);
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE ||
          node.matches('button, script, style, svg, [hidden], [aria-hidden="true"]') ||
          getComputedStyle(node).display === "none") return;
      if (node.matches('.katex, .katex-display')) {
        const tex = node.querySelector('annotation[encoding="application/x-tex"]');
        if (tex) {
          const delim = node.matches('.katex-display') ? '$$' : '$';
          pieces.push(delim + tex.textContent + delim);
          return;
        }
      }
      if (node.matches("br")) pieces.push("\n");
      if (node.matches("li")) pieces.push("- ");
      for (const child of node.childNodes) read(child);
      if (node.matches("td, th")) pieces.push("\t");
      if (node.matches("p, div, li, tr, pre, h1, h2, h3, h4, blockquote")) pieces.push("\n");
    }
    read(el);
    const text = pieces.join("").trim();
    if (!text) continue;
    if (!human) last = text;
    turns.push((human ? "User" : gpt ? "ChatGPT" : "Claude") + ":\n" + text);
  }
  return [window.getSelection().toString(), last, turns.join("\n\n")];
})
"""

# Run in Qt's isolated application world. Never click Send or synthesize
# keyboard events. Check the destination again inside the actual document.
INSERT = r"""
(function(expected, text) {
  if (location.href !== expected) return "The destination changed. Please try again.";
  const selector = location.hostname === "chatgpt.com" ?
    '#prompt-textarea' :
    '[data-testid="chat-input"][contenteditable], div.ProseMirror[contenteditable="true"]';
  const editors = Array.from(document.querySelectorAll(selector)).filter(e =>
    e.getClientRects().length && (e.isContentEditable ||
      (e instanceof HTMLTextAreaElement && !e.disabled && !e.readOnly)));
  if (editors.length !== 1) return "Could not identify a single message box. Check the destination tab.";
  const box = editors[0];
  if (box.value || box.textContent || box.querySelector("img, [contenteditable=false]"))
    return "The destination already has a draft. Choose an empty message box.";
  box.focus();
  if (document.activeElement !== box || location.href !== expected || box.value || box.textContent)
    return "Could not focus an empty message box.";
  if (!document.execCommand("insertText", false, text) || !(box.value || box.textContent))
    return "Insertion could not be confirmed. Check the draft before trying again.";
  return "ok";
})
"""


def script(code, url, *args):
    values = [url.toString(QUrl.ComponentFormattingOption.FullyEncoded), *args]
    return code + "(" + ", ".join(json.dumps(v) for v in values) + ");"


class Review(QDialog):
    def __init__(self, parent, source, choices, targets):
        super().__init__(parent)
        self.setWindowTitle("Transfer to another tab")
        self.resize(700, 560)
        form = QFormLayout(self)
        origin = QLabel()
        origin.setTextFormat(Qt.TextFormat.PlainText)
        origin.setText(source)
        origin.setWordWrap(True)
        form.addRow("From", origin)
        self.target = QComboBox()
        self.target.addItems(targets)
        self.target.setCurrentIndex(-1)
        self.target.setPlaceholderText("Choose a destination tab")
        form.addRow("To", self.target)
        kind = QComboBox()
        for name, value in zip(("Selected text", "Last AI response", "Loaded conversation"), choices):
            if value.strip():
                kind.addItem(name, value)
        form.addRow("Content", kind)
        self.preview = QPlainTextEdit()
        self.preview.setPlainText(kind.currentData())
        kind.currentIndexChanged.connect(lambda: self.preview.setPlainText(kind.currentData()))
        form.addRow("Editable text", self.preview)
        self.instruction = QPlainTextEdit()
        self.instruction.setPlaceholderText("Optional, e.g. Please independently referee this proof.")
        self.instruction.setMaximumHeight(85)
        form.addRow("Append", self.instruction)
        notice = QLabel("The destination site can see the draft once inserted. You decide when to send it.")
        notice.setWordWrap(True)
        form.addRow(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        insert = buttons.addButton("Insert draft", QDialogButtonBox.ButtonRole.AcceptRole)
        insert.setEnabled(False)

        def validate():
            insert.setEnabled(self.target.currentIndex() >= 0 and bool(self.preview.toPlainText().strip()))

        self.target.currentIndexChanged.connect(validate)
        self.preview.textChanged.connect(validate)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def message(self):
        extra = self.instruction.toPlainText().strip()
        return self.preview.toPlainText() + ("\n\n" + extra if extra else "")


def transfer(tabs):
    source = tabs.currentWidget()
    address = source.url()

    def warn(message):
        QMessageBox.information(tabs, "Transfer", message)

    def describe(view):
        i = tabs.indexOf(view)
        title = tabs.tabToolTip(i) or tabs.tabText(i)
        return f"{i + 1}. {chat_site(view.url())} — {title[:85]}"

    def review(choices):
        if tabs.currentWidget() != source or source.url() != address:
            return
        if not choices or not any(item.strip() for item in choices):
            return warn("No messages found. Select some text in the conversation and try again.")
        targets = [(v, v.url()) for v in (tabs.widget(i) for i in range(tabs.count()))
                   if v != source and chat_site(v.url())]
        if not targets:
            return warn("Open another Claude or ChatGPT chat tab first.")
        dialog = Review(tabs, describe(source), choices, [describe(v) for v, _ in targets])
        try:
            if not dialog.exec():
                return
            view, url = targets[dialog.target.currentIndex()]
            if tabs.indexOf(view) < 0 or view.url() != url:
                return warn("The destination changed. Please try again.")
            tabs.setCurrentWidget(view)
            view.page().runJavaScript(script(INSERT, url, dialog.message()), 1, finished)
        finally:
            dialog.deleteLater()

    def finished(result):
        if result != "ok":
            QTimer.singleShot(0, lambda: warn(result or "Check the destination draft before retrying."))

    if not chat_site(address):
        return warn("Open a Claude or ChatGPT conversation first.")
    # Leave the WebEngine callback before opening a modal dialog.
    source.page().runJavaScript(script(READ, address), 1,
                                lambda data: QTimer.singleShot(0, lambda: review(data)))
