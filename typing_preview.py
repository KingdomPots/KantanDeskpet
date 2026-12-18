"""Local, bounded preview of edits reported by Windows accessibility."""
from dataclasses import dataclass
import os
import re
from threading import Event, Thread
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel
from localization import tr, on_language_change

CONTEXT_LIMIT = 160
DISPLAY_LIMIT = 75
WORD_END = re.compile(r"(?<![\w'’])([^\W\d_]+(?:['’][^\W\d_]+)*)[^\w'’]+\Z")


@dataclass(frozen=True)
class Reading:
    field: tuple
    text: str
    at_start: bool = True
    after_caret: str = ""


class RecentEdits:
    """Keep only text inserted after a baseline in the same focused field."""
    def __init__(self):
        self.previous = None
        self.visible = ""

    def update(self, reading):
        previous, self.previous = self.previous, reading
        if reading is None and previous is None:
            return None
        if not reading or not previous or reading.field != previous.field:
            self.visible = ""
            return "", ""
        if previous.after_caret != reading.after_caret:
            self.visible = ""
            return "", ""
        before, after = previous.text, reading.text
        if before == after:
            return None
        if after.startswith(before) and (before or previous.at_start):
            inserted = after[len(before):]
        elif before.startswith(after):
            count = len(before)-len(after)
            self.visible = self.visible[:-count] if count <= len(self.visible) else ""
            return self.visible, ""
        elif not reading.at_start:
            # A bounded caret range slides forward once it fills up.
            overlap = next((size for size in range(min(len(before), len(after)-1), 11, -1)
                            if before.endswith(after[:size])), 0)
            inserted = after[overlap:] if overlap else ""
        else:
            inserted = ""
        if not inserted or len(inserted) > 40:
            self.visible = ""
            return "", ""
        self.visible = (self.visible + inserted)[-DISPLAY_LIMIT:]
        match = WORD_END.search(self.visible)
        return self.visible, match[1] if match else ""


class WindowsTextReader:
    def __init__(self, client):
        import ctypes
        self.user32 = ctypes.windll.user32
        self.user32.GetForegroundWindow.restype = ctypes.c_void_p
        self.ctypes = ctypes
        # Generate bindings in memory so launch never writes into site-packages.
        client.gen_dir = None
        self.uia = client.GetModule("UIAutomationCore.dll")
        self.automation = client.CreateObject(self.uia.CUIAutomation, interface=self.uia.IUIAutomation)

    def focused_text(self):
        foreground = self.user32.GetForegroundWindow()
        if not foreground:
            return None
        pid = self.ctypes.c_ulong()
        self.user32.GetWindowThreadProcessId(self.ctypes.c_void_p(foreground), self.ctypes.byref(pid))
        if not pid.value or pid.value == os.getpid():
            return None
        return self.read_element(self.automation.GetFocusedElement(), foreground)

    def read_element(self, field, foreground):
        uia = self.uia
        if (not field or field.CurrentProcessId == os.getpid()
                or field.CurrentControlType not in (uia.UIA_EditControlTypeId, uia.UIA_DocumentControlTypeId)
                or field.GetCurrentPropertyValueEx(uia.UIA_IsPasswordPropertyId, True) is not False):
            return None

        editable = field.GetCurrentPattern(uia.UIA_ValuePatternId)
        if editable:
            editable = editable.QueryInterface(uia.IUIAutomationValuePattern)
            if editable.CurrentIsReadOnly:
                return None
        identity = (foreground, field.CurrentProcessId, *field.GetRuntimeId())
        accessible_text = field.GetCurrentPattern(uia.UIA_TextPattern2Id)
        active, caret = False, None
        if accessible_text:
            accessible_text = accessible_text.QueryInterface(uia.IUIAutomationTextPattern2)
            active, caret = accessible_text.GetCaretRange()
        if active and caret:
            if not editable and caret.GetAttributeValue(uia.UIA_IsReadOnlyAttributeId) is not False:
                return None
            trailing = caret.Clone()
            trailing.MoveEndpointByUnit(uia.TextPatternRangeEndpoint_End, uia.TextUnit_Character, 16)
            moved = caret.MoveEndpointByUnit(uia.TextPatternRangeEndpoint_Start,
                                             uia.TextUnit_Character, -CONTEXT_LIMIT)
            return Reading(identity, caret.GetText(CONTEXT_LIMIT) or "",
                           abs(moved) < CONTEXT_LIMIT, trailing.GetText(16) or "")
        if editable:
            value = editable.CurrentValue
            if value is not None and len(value) <= CONTEXT_LIMIT:
                return Reading(identity, value)
        return None


class TypingPreview(QObject):
    update = Signal(int, str, str)
    unavailable = Signal(int)

    def __init__(self, pet):
        super().__init__(pet)
        self.pet = pet
        self.worker = None
        self.stopping = None
        self.generation = 0
        flags = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                 | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.bubble = QLabel(pet, flags)
        on_language_change(self.bubble, self.refresh_language)
        self.bubble.setAttribute(Qt.WA_ShowWithoutActivating)
        self.bubble.setTextFormat(Qt.PlainText)
        self.bubble.setWordWrap(True)
        self.bubble.setFixedWidth(250)
        self.bubble.setStyleSheet(
            "QLabel { background:#292e33; color:#e4e8e8; border:1px solid #598679;"
            " border-radius:5px; padding:8px; }"
        )
        self.expiry = QTimer(self)
        self.unavailable_visible = False
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(self.clear)
        self.update.connect(self.show_text)
        self.unavailable.connect(self.show_unavailable)

    def refresh_language(self):
        # The bubble is transient; if it currently shows a built-in status, refresh it.
        if self.unavailable_visible:
            self.bubble.setText(tr("Typing preview unavailable"))

    def start(self):
        if self.stopping is not None:
            return
        try:
            import comtypes
            import comtypes.client
        except ImportError:
            self.show_unavailable(self.generation)
            return
        self.generation += 1
        self.stopping = Event()
        self.worker = Thread(target=self.observe, args=(comtypes, self.stopping, self.generation),
                             daemon=True)
        self.worker.start()

    def stop(self):
        self.generation += 1
        if self.stopping is not None:
            self.stopping.set()
            self.stopping = self.worker = None
        self.clear()

    def observe(self, comtypes, stopping, generation):
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            self.unavailable.emit(generation)
            return
        try:
            self.sample_edits(comtypes, stopping, generation)
        finally:
            comtypes.CoUninitialize()

    def sample_edits(self, comtypes, stopping, generation):
        try:
            reader = WindowsTextReader(comtypes.client)
        except (OSError, ImportError, AttributeError, comtypes.COMError):
            self.unavailable.emit(generation)
            return
        edits = RecentEdits()
        last_change = 0
        while not stopping.is_set():
            try:
                reading = reader.focused_text()
            except (OSError, TypeError, comtypes.COMError):
                reading = None
            now = time.monotonic()
            if now-last_change > 2.2:
                edits.visible = ""
            result = edits.update(reading)
            if result is not None and not stopping.is_set():
                text, word = result
                if text:
                    last_change = now
                self.update.emit(generation, text, word)
            stopping.wait(0.10)

    def show_text(self, generation, text, word):
        if generation != self.generation or not self.pet.isVisible():
            return
        if self.pet.chat_bubble.isVisible() or not text.strip():
            self.clear()
            return
        if word:
            from PySide6.QtCore import QLocale
            from spelling import spelling
            language = self.pet.s.companion_settings.value(
                "companion/language", QLocale.system().name().replace("_", "-"), type=str
            )
            try:
                flagged, suggestions = spelling(word, language)
            except OSError:
                flagged, suggestions = False, []
            if flagged:
                hint = tr("Spelling · {suggestion}").format(suggestion=suggestions[0]) if suggestions else tr("Check spelling")
                text = f"{text.rstrip()}\n{hint}"
        self.bubble.setText(text)
        self.unavailable_visible = False
        self.bubble.adjustSize()
        self.reposition()
        self.bubble.show()
        self.expiry.start(2200)

    def show_unavailable(self, generation):
        if generation == self.generation and self.pet.isVisible() and not self.pet.chat_bubble.isVisible():
            self.unavailable_visible = True
            self.bubble.setText(tr("Typing preview unavailable"))
            self.bubble.adjustSize()
            self.reposition()
            self.bubble.show()
            self.expiry.start(2200)

    def clear(self):
        self.expiry.stop()
        self.unavailable_visible = False
        self.bubble.hide()
        self.bubble.clear()

    def reposition(self):
        area = self.pet.screen().availableGeometry()
        x = self.pet.x() + (self.pet.width() - self.bubble.width())//2
        y = self.pet.y() - self.bubble.height() + 12
        if y < area.top():
            y = self.pet.y() + self.pet.height() - 12
        x = max(area.left(), min(x, area.right()-self.bubble.width()+1))
        y = max(area.top(), min(y, area.bottom()-self.bubble.height()+1))
        self.bubble.move(x, y)
