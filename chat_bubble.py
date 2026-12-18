"""Non-activating speech bubble for the desktop companion."""
import re

from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QColor
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout


class ChatBubble(QWidget):
    """Floating speech bubble; optionally sequence speech with ``speak(text)``.

    When a speak callback is supplied it receives one page at a time. Call
    ``speech_finished()`` when playback ends to start the next page. Without a
    callback, long text advances automatically on a timer.
    """
    PAGE_CHARS = 180
    interrupted = Signal()
    dismissed = Signal()

    def __init__(self, pet):
        flags = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                 | Qt.WindowDoesNotAcceptFocus)
        super().__init__(pet, flags)
        self.pet = pet
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(0)
        self.label.setStyleSheet("color:#f2f4f4; background:transparent; padding:10px;")
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(2, 2, 2, 13)
        self.content_layout.addWidget(self.label)
        self.setMaximumWidth(286)
        self.below = False
        self.pages = []
        self.page_index = 0
        self.speak_callback = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._next_page)
        pet.installEventFilter(self)

    def show_text(self, text, speak=None):
        self.timer.stop()
        self.speak_callback = speak
        self.pages = self._paginate(str(text))
        self.page_index = 0
        self._display_page()

    def _paginate(self, text):
        text = " ".join(text.split())
        if not text:
            return []
        # Keep sentences intact when possible; split oversized sentences on words.
        sentences = re.split(r'(?<=[.!?])\s+|(?<=[。！？])', text)
        pages, page = [], ""
        for sentence in sentences:
            while len(sentence) > self.PAGE_CHARS:
                cut = sentence.rfind(" ", 0, self.PAGE_CHARS + 1)
                if cut < 1: cut = self.PAGE_CHARS
                part, sentence = sentence[:cut].strip(), sentence[cut:].strip()
                if page: pages.append(page); page = ""
                pages.append(part)
            if page and len(page) + len(sentence) + 1 > self.PAGE_CHARS:
                pages.append(page); page = ""
            page = (page + " " + sentence).strip()
        if page: pages.append(page)
        return pages

    def _display_page(self):
        if not self.pages or not self.pet.isVisible():
            self.clear(); return
        display = re.sub(r"(\S{32})", lambda m: m.group(1) + "\u200b", self.pages[self.page_index])
        self.label.setText(display)
        self.label.setMaximumWidth(270)
        self.label.adjustSize()
        self.adjustSize()
        self.reposition()
        self.show()
        if self.speak_callback:
            self.speak_callback(self.pages[self.page_index])
        else:
            self.timer.start(max(5000, min(12000, len(self.pages[self.page_index]) * 45)))

    def _next_page(self):
        if self.page_index + 1 < len(self.pages):
            self.page_index += 1
            self._display_page()
        else:
            self.clear()

    def speech_finished(self):
        self._next_page()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.interrupted.emit()
            self._next_page()
        else:
            super().mousePressEvent(event)

    def thinking(self):
        self.show_text("…")
        self.timer.stop()

    def clear(self):
        self.timer.stop()
        self.pages = []
        self.speak_callback = None
        self.hide()
        self.label.clear()
        self.dismissed.emit()

    def reposition(self):
        screen = self.pet.screen()
        if not screen: return
        area = screen.availableGeometry()
        x = self.pet.x() + (self.pet.width() - self.width()) // 2
        y = self.pet.y() - self.height() - 12
        self.below = y < area.top()
        if self.below:
            y = self.pet.y() + self.pet.height() + 12
        self.content_layout.setContentsMargins(2, 13 if self.below else 2, 2, 2 if self.below else 13)
        self.update()
        x = max(area.left(), min(x, area.right() - self.width() + 1))
        y = max(area.top(), min(y, area.bottom() - self.height() + 1))
        chat = getattr(getattr(self.pet, "s", None), "companion", None)
        if chat and chat.isVisible() and not chat.expanded:
            bar = chat.frameGeometry()
            if y <= bar.bottom() and y + self.height() > bar.top():
                y = bar.bottom() + 6 if self.below else bar.top() - self.height() - 6
                y = max(area.top(), min(y, area.bottom() - self.height() + 1))
        self.move(x, y)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#78a99a"))
        painter.setBrush(QColor("#292e33"))
        if self.below:
            painter.translate(0, self.height())
            painter.scale(1, -1)
        body = QRectF(1, 1, self.width()-2, self.height()-13)
        path = QPainterPath()
        path.addRoundedRect(body, 9, 9)
        center = max(15, min(self.width() - 15, self.pet.x() + self.pet.width() / 2 - self.x()))
        tail = QPainterPath(QPointF(center-7, body.bottom()-1))
        tail.lineTo(center, self.height()-2)
        tail.lineTo(center+7, body.bottom()-1)
        tail.closeSubpath()
        painter.drawPath(path.united(tail))

    def eventFilter(self, obj, event):
        if obj is self.pet:
            if event.type() == event.Type.Move:
                if self.isVisible(): self.reposition()
            elif event.type() == event.Type.Hide:
                self.clear()
        return super().eventFilter(obj, event)
