"""Shared Deskpet companion window with local speech, practice and API chat."""
from chat_providers import PRESETS, chat_url, make_request, read_reply
import time
from datetime import date
from offline_chat import OfflineChat, PERSONALITIES
from pet_identity import profile_for

from PySide6.QtCore import QByteArray, QEvent, QLocale, QTimer, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QSlider, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from ui_icons import ICON_SIZE, command_button as button, icon
from localization import tr, bind, on_language_change, locale_code

class MessageBox(QPlainTextEdit):
    """Enter sends the message. Shift+Enter inserts a new line."""
    def __init__(self, submit):
        super().__init__()
        self.submit = submit
        self.composing = False
        self.compact = False
        self.setTabChangesFocus(True)
        self.textChanged.connect(self.fit)
        self.fit()

    def fit(self):
        lines = min(4, sum(max(1, block.layout().lineCount()) for block in self.blocks()))
        self.setFixedHeight(max(30, self.fontMetrics().lineSpacing() * lines + (12 if self.compact else 24)))

    def blocks(self):
        block = self.document().begin()
        while block.isValid():
            yield block
            block = block.next()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier and not self.composing:
            if not event.isAutoRepeat():
                self.submit()
        else:
            super().keyPressEvent(event)

    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self.setPlainText(text)


class Companion(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.pet = getattr(parent, "pet", None)
        self.profile = profile_for(settings, getattr(parent, "path", None))
        self.prefix = f"profiles/{self.profile}/"
        self.offline = OfflineChat()
        self.playing_page = False
        self.first_open = True
        if self.pet:
            self.pet.chat_bubble.interrupted.connect(self.stop_voice)
            self.pet.chat_bubble.dismissed.connect(self.react)
        self.settings = settings
        bind(self, "setWindowTitle", "Deskpet Companion")
        self.resize(390, 420)
        self.setMinimumSize(320, 360)
        self.messages = []
        self.exchanges = []
        self.last_reply = ""
        self.reply = None
        self.network = QNetworkAccessManager(self)
        self.network.setRedirectPolicy(QNetworkRequest.ManualRedirectPolicy)
        self.request_timer = QTimer(self)
        self.request_timer.setSingleShot(True)
        self.request_timer.timeout.connect(self.timeout_request)
        engines = QTextToSpeech.availableEngines()
        self.speech = QTextToSpeech("sapi", self) if "sapi" in engines else QTextToSpeech(self)
        self.default_voice = self.speech.voice()
        self.voices = {}
        for locale in self.speech.availableLocales():
            self.speech.setLocale(locale)
            for voice in self.speech.availableVoices():
                self.voices[f"{voice.name()} · {voice.locale().bcp47Name()}"] = voice
        if self.default_voice.name():
            self.speech.setVoice(self.default_voice)

        layout = self.outer_layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.build_chat()
        self.build_settings()
        self.tabs.setIconSize(ICON_SIZE)
        self.tabs.currentChanged.connect(self.update_tab_icons)
        self.update_tab_icons(self.tabs.currentIndex())
        self.speech.stateChanged.connect(self.speech_changed)
        self.greet()
        self.expanded = True
        if self.pet:
            self.build_compact()
            self.pet.installEventFilter(self)
            self.expand_shortcut = QShortcut(QKeySequence("Ctrl+E"), self)
            self.expand_shortcut.activated.connect(self.toggle_expanded)
            self.set_expanded(False)
        self._status_key = "Offline"
        self._status_args = {}
        on_language_change(self, self.refresh_language)

    def refresh_language(self):
        self.greet()
        self.tabs.setTabText(0, tr("Chat"))
        self.tabs.setTabText(1, tr("Settings"))
        self.message.setPlaceholderText(tr("Message your pet"))
        if self._status_key is not None:
            self.chat_status.setText(tr(self._status_key).format(**self._status_args))
        self.connection_status.setText(self.chat_status.text())
        self._refresh_settings_labels()
        self.transcript.clear()
        for exchange in self.exchanges:
            self.append_exchange(*exchange)

    def tab(self, title):
        page = QWidget()
        page.setObjectName("companionPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        self.tabs.addTab(page, tr(title))
        return layout

    def update_tab_icons(self, current):
        for index, name in enumerate(("message-circle", "settings-2")):
            color = "#182d27" if index == current else "#dce6e4"
            self.tabs.setTabIcon(index, icon(name, color))

    def build_chat(self):
        layout = self.chat_layout = self.tab("Chat")
        self.greeting = QLabel()
        self.greeting.setObjectName("sectionTitle")
        self.greeting.setTextFormat(Qt.PlainText)
        self.greeting.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(self.greeting, 1)
        self.audio = button("Read chat replies aloud", self.toggle_audio, header, "volume-2", compact=True)
        self.audio.setCheckable(True)
        if self.pet:
            self.collapse_button = button("Collapse chat", self.toggle_expanded, header, "chevron-down", compact=True)
            self.more = button("More", self.open_menu, header, "settings-2", compact=True)
        layout.addLayout(header)
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setTextFormat(Qt.PlainText)
        layout.addWidget(self.intro)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        layout.addWidget(self.transcript, 1)
        self.message = MessageBox(self.send)
        self.message.setPlaceholderText(tr("Message your pet"))
        layout.addWidget(self.message)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.send_button = button("Send", self.send, row, "send", tooltip="Send message (Enter)", color="#182d27")
        self.send_button.setObjectName("primary")
        self.read_button = button("Read reply", lambda: self.speak(self.last_reply), row, "volume-2", compact=True)
        self.read_button.setEnabled(False)
        self.cancel_button = button("Cancel", self.cancel_request, row, "square", compact=True)
        self.cancel_button.hide()
        self.reset_button = button("New chat", self.clear_chat, row, "plus", compact=True)
        self.chat_status = QLabel(tr("Offline"))
        self.chat_status.setWordWrap(True)
        self.chat_status.setObjectName("viewStatus")
        footer = QHBoxLayout()
        layout.addLayout(footer)
        footer.addWidget(self.chat_status, 1)
        self.api_settings_button = button("API settings", self.open_api_settings, footer, "key-round")

    def build_compact(self):
        self.compact = QWidget()
        self.compact.setObjectName("compactChat")
        self.compact.setStyleSheet("""
            QWidget#compactChat { background:#263731; border:1px solid #83cdb6; border-radius:8px; }
            QWidget#compactChat QPlainTextEdit { background:#1e2825; border:0; padding:2px 5px; border-radius:5px; }
            QWidget#compactChat QToolButton { background:#354d43; border:0; border-radius:5px; }
            QWidget#compactChat QToolButton:hover { background:#48705f; }
        """)
        self.compact_row = QHBoxLayout(self.compact)
        self.compact_row.setContentsMargins(6, 6, 6, 6)
        self.compact_row.setSpacing(4)
        self.compact_send = button("Send", self.send, self.compact_row, "send", compact=True,
                                   tooltip="Send message (Enter)")
        self.compact_stop = button("Cancel", self.cancel_request, self.compact_row, "square", compact=True)
        self.expand_button = button("Expand chat", self.toggle_expanded, self.compact_row, "chevron-up", compact=True)
        for control in (self.compact_send, self.compact_stop, self.expand_button):
            control.setFixedSize(28, 28)
        self.compact_stop.hide()
        self.outer_layout.addWidget(self.compact)
        self.compact.hide()
        self.message.textChanged.connect(self.fit_compact)
        self.compact_send.setFocusPolicy(Qt.NoFocus)
        self.compact_stop.setFocusPolicy(Qt.NoFocus)
        self.send_button.setFocusPolicy(Qt.NoFocus)

    def fit_compact(self):
        if not self.pet or self.expanded:
            return
        self.message.fit()
        self.setFixedSize(320, max(44, self.message.height() + 12))
        if self.isVisible():
            self.place_near_pet()

    def toggle_expanded(self):
        self.set_expanded(not self.expanded)

    def set_expanded(self, expanded):
        if not self.pet or expanded == self.expanded:
            return
        visible = self.isVisible()
        self.expanded = expanded
        if expanded:
            self.compact_row.removeWidget(self.message)
            self.chat_layout.insertWidget(3, self.message)
            self.message.compact = False
            self.message.fit()
            self.compact.hide()
            self.tabs.show()
            self.outer_layout.setContentsMargins(12, 12, 12, 12)
            self.setMaximumSize(16777215, 16777215)
            self.setMinimumSize(320, 360)
            self.setWindowFlag(Qt.FramelessWindowHint, False)
            self.resize(390, 420)
        else:
            self.tabs.setCurrentIndex(0)
            self.chat_layout.removeWidget(self.message)
            self.compact_row.insertWidget(0, self.message, 1)
            self.message.compact = True
            self.message.fit()
            self.tabs.hide()
            self.compact.show()
            self.outer_layout.setContentsMargins(0, 0, 0, 0)
            self.setMinimumSize(0, 0)
            self.setWindowFlag(Qt.FramelessWindowHint, True)
            self.fit_compact()
        self.message.show()
        if visible:
            self.show()
            self.place_near_pet()
            self.raise_()
            self.activateWindow()
            self.message.setFocus()

    def open_chat(self, expanded=False, settings=False):
        self.set_expanded(expanded or settings)
        self.tabs.setCurrentIndex(1 if settings else 0)
        self.show()
        if self.pet:
            self.place_near_pet()
        self.raise_()
        self.activateWindow()
        if settings:
            self.provider.setFocus()
        else:
            self.begin_chat()
            self.activateWindow()
            self.message.setFocus()

    def eventFilter(self, watched, event):
        if watched is self.pet and event.type() in (QEvent.Move, QEvent.Resize) and self.isVisible():
            self.place_near_pet()
        return super().eventFilter(watched, event)

    def open_api_settings(self):
        self.tabs.setCurrentWidget(self.settings_page)
        self.provider.setFocus()

    def settings_section(self, layout, title):
        heading = QLabel(tr(title))
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        self._section_headings = getattr(self, "_section_headings", [])
        self._section_headings.append((heading, title))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(7)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        layout.addLayout(form)
        self._forms = getattr(self, "_forms", [])
        self._forms.append((form, []))
        return form

    def build_settings(self):
        self.settings_page = QScrollArea()
        self.settings_page.setWidgetResizable(True)
        self.settings_page.setFrameShape(QScrollArea.NoFrame)
        self.tabs.addTab(self.settings_page, tr("Settings"))
        content = QWidget()
        content.setObjectName("companionPage")
        self.settings_page.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        form = self.settings_section(layout, "API connection")
        self.enable_ai = QCheckBox()
        bind(self.enable_ai, "setText", "Enable AI conversation")
        form.addRow(self.enable_ai)
        self.provider = QComboBox()
        self.provider.addItems(PRESETS)
        default = "Custom" if self.settings.value("companion/endpoint") else "DeepSeek"
        self.provider.setCurrentText(self.settings.value("companion/provider", default))
        self._add_form_row(form, "Reply provider", self.provider)
        endpoint, model = PRESETS[self.provider.currentText()]
        self.endpoint = self.field(form, "API URL", "endpoint", endpoint,
                                   placeholder="https://provider.example/v1")
        self.model = self.field(form, "Model", "model", model, placeholder="Provider model ID")
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        bind(self.api_key, "setPlaceholderText", "Session only")
        bind(self.api_key, "setToolTip", "Enter the API key for this provider. Local servers may accept a blank key.")
        bind(self.endpoint, "setToolTip", "Provider base URL. Use HTTPS for remote providers or HTTP for localhost.")
        bind(self.model, "setToolTip", "Enter the exact model ID from your provider.")
        self._add_form_row(form, "API key", self.api_key)
        self.endpoint.textChanged.connect(self.api_key.clear)
        self.provider.currentIndexChanged.connect(self.provider_changed)
        self.enable_ai.toggled.connect(self.connection_changed)
        self.endpoint.textChanged.connect(self.connection_changed)
        self.model.textChanged.connect(self.connection_changed)
        self.api_key.textChanged.connect(self.connection_changed)
        notice = QLabel()
        notice.setWordWrap(True)
        bind(notice, "setText", "AI sends recent chat, names and personality to this endpoint. Testing sends only a greeting. Keys stay in memory.")
        layout.addWidget(notice)
        connection = QHBoxLayout()
        layout.addLayout(connection)
        self.test_button = button("Test connection", lambda: self.request_chat("Hello", True), connection, "key-round")
        self.connection_status = QLabel()
        self.connection_status.setWordWrap(True)
        self.connection_status.setTextFormat(Qt.PlainText)
        connection.addWidget(self.connection_status, 1)
        self.chat_status.setTextFormat(Qt.PlainText)
        self.chat_status.setText(tr("Offline"))
        form = self.settings_section(layout, "Preferences")
        self.nickname = self.field(form, "Pet name", "nickname")
        self.nickname.setMaxLength(40)
        self.nickname.textChanged.connect(self.greet)
        self.nickname.textChanged.connect(self.messages.clear)
        self.temperament = QComboBox()
        for value in PERSONALITIES:
            self.temperament.addItem(tr(value.title()), value)
        self.temperament.setCurrentIndex(max(0, self.temperament.findData(
            self.settings.value(self.prefix + "temperament", "friendly"))))
        self.temperament.currentIndexChanged.connect(lambda: self.settings.setValue(
            self.prefix + "temperament", self.temperament.currentData()))
        self._add_form_row(form, "Personality", self.temperament)
        self.address = self.field(form, "Address me as", "address", placeholder="Name or nickname")
        self.instructions = self.field(form, "Pet personality", "personality",
                                       placeholder="Friendly, concise, encouraging")
        self.language = self.field(form, "Spelling language", "language", QLocale.system().name().replace("_", "-"))
        self.voice = QComboBox()
        self.voice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.voice.setMinimumContentsLength(10)
        self.voice.addItem(tr("System default"), "")
        for label in sorted(self.voices):
            self.voice.addItem(label, label)
        index = self.voice.findData(self.settings.value(self.prefix + "voice", ""))
        self.voice.setCurrentIndex(max(0, index))
        self.voice.currentIndexChanged.connect(
            lambda: self.settings.setValue(self.prefix + "voice", self.voice.currentData())
        )
        self._add_form_row(form, "Voice", self.voice)
        self.read_replies = QCheckBox("Read chat replies aloud")
        self.read_replies.setChecked(self.settings.value(self.prefix + "readReplies", False, type=bool))
        self.read_replies.toggled.connect(
            lambda value: self.settings.setValue(self.prefix + "readReplies", value)
        )
        bind(self.read_replies, "setText", "Read chat replies aloud")
        form.addRow(self.read_replies)
        self.audio.setChecked(self.read_replies.isChecked())
        self.read_replies.toggled.connect(self.audio.setChecked)
        self.read_replies.toggled.connect(lambda enabled: None if enabled else self.stop_voice())
        for label, key, low, default, setter in [
                ("Volume", "volume", 0, 90, self.speech.setVolume),
                ("Speech rate", "rate", -100, 0, self.speech.setRate)]:
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, 100)
            slider.setValue(self.settings.value(self.prefix + key, default, type=int))
            setter(slider.value() / 100)
            slider.valueChanged.connect(lambda value, fn=setter, k=key: (
                fn(value / 100), self.settings.setValue(self.prefix + k, value)))
            self._add_form_row(form, label, slider)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.test_voice_button = button("Test voice", lambda: self.speak(self.greeting.text()), row, "volume-2")
        self.stop_speech_button = button("Stop speech", self.stop_voice, row, "volume-x", compact=True)
        layout.addStretch()
        self.speech_status = QLabel()
        self.speech_status.setWordWrap(True)
        layout.addWidget(self.speech_status)
        self.speech.errorOccurred.connect(lambda reason, message: self.speech_status.setText(message))

    def _refresh_settings_labels(self):
        self.setWindowTitle(tr("Deskpet Companion"))
        for form, rows in getattr(self, "_forms", []):
            for label, widget in rows:
                form.labelForField(widget).setText(tr(label))
        for heading, title in getattr(self, "_section_headings", []):
            heading.setText(tr(title))
        for i, value in enumerate(PERSONALITIES):
            self.temperament.setItemText(i, tr(value.title()))
        self.address.setPlaceholderText(tr("Name or nickname"))
        self.instructions.setPlaceholderText(tr("Friendly, concise, encouraging"))
        self.endpoint.setPlaceholderText(tr("https://provider.example/v1"))
        self.model.setPlaceholderText(tr("Provider model ID"))
        self.api_key.setPlaceholderText(tr("Session only"))
        self.voice.setItemText(0, tr("System default"))

    def field(self, form, label, key, default="", placeholder=""):
        storage = ("companion/" if key in ("endpoint", "model", "language") else self.prefix) + key
        if key in ("address", "personality"):
            default = self.settings.value(f"companion/{key}", default, type=str)
        box = QLineEdit(self.settings.value(storage, default, type=str))
        box.setMaxLength(1000)
        box.textChanged.connect(lambda value: self.settings.setValue(storage, value))
        if key == "address":
            box.textChanged.connect(self.greet)
        box.setPlaceholderText(tr(placeholder) if placeholder else "")
        self._add_form_row(form, label, box)
        return box

    def _add_form_row(self, form, label, widget):
        form.addRow(tr(label), widget)
        for known_form, rows in self._forms:
            if known_form is form:
                rows.append((label, widget))
                break

    def set_chat_status(self, key, **values):
        self._status_key, self._status_args = key, values
        self.chat_status.setText(tr(key).format(**values))
        self.connection_status.setText(self.chat_status.text())

    def open_menu(self):
        self.pet.show_menu(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def toggle_audio(self):
        self.read_replies.setChecked(self.audio.isChecked())

    def place_near_pet(self):
        area = self.pet.screen().availableGeometry()
        rect = self.pet.frameGeometry()
        width, height = self.frameGeometry().size().toTuple()
        x = rect.center().x() - width // 2
        y = rect.bottom() + 8
        if self.expanded:
            x = rect.right() + 10
            if x + width > area.right():
                x = rect.left() - width - 10
            y = rect.center().y() - height // 2
        elif y + height > area.bottom() + 1:
            y = rect.top() - height - 8
        self.move(max(area.left(), min(x, area.right() - width + 1)),
                  max(area.top(), min(y, area.bottom() - height + 1)))

        if self.pet.chat_bubble.isVisible():
            self.pet.chat_bubble.reposition()

    def begin_chat(self):
        self.message.setFocus()
        if self.first_open:
            self.first_open = False
            if not self.settings.contains(self.prefix + "met"):
                self.settings.setValue(self.prefix + "met", date.today().isoformat())
            if not self.nickname.text().strip():
                self.display_bubble(self.intro.text())

    def greet(self):
        name = self.address.text().strip()
        pet = self.nickname.text().strip()
        self.greeting.setText(pet or (tr("Hi, {name}.").format(name=name) if name else tr("Hi there.")))
        self.intro.setText(tr("Give me a name with /name Mochi, or just say hello!"))
        self.intro.setVisible(not pet)

    def speak(self, text):
        if not text.strip():
            return
        if self.speech.state() == QTextToSpeech.Error:
            message = self.speech.errorString() or tr("A system voice is unavailable.")
            self.speech_status.setText(message)
            self._status_key = None
            self.chat_status.setText(message)
            return
        if self.playing_page:
            self.stop_voice()
        self.speech.stop()
        voice = self.voices.get(self.voice.currentData(), self.default_voice)
        if voice.name():
            self.speech.setVoice(voice)
        self.speech.say(text.strip())

    def react(self, state=None):
        if not self.pet:
            return
        self.pet.reaction = state
        self.pet.reaction_since = time.monotonic()
        self.pet.s.draw()

    def stop_voice(self):
        self.playing_page = False
        self.speech.stop()
        if self.pet and self.pet.chat_bubble.speak_callback:
            self.pet.chat_bubble.speak_callback = None
            self.pet.chat_bubble.timer.start(5000)

    def speech_changed(self, state):
        if self.playing_page and state in (QTextToSpeech.Ready, QTextToSpeech.Error):
            self.playing_page = False
            if state == QTextToSpeech.Error:
                self.stop_voice()
            else:
                self.pet.chat_bubble.speech_finished()

    def speak_page(self, text):
        if self.speech.state() == QTextToSpeech.Error:
            self.stop_voice()
        else:
            self.speak(text)
            self.playing_page = True

    def display_bubble(self, text, action=None):
        self.stop_voice()
        if self.pet and self.pet.isVisible():
            self.pet.typing_preview.clear()
            self.react("Hopping" if action == "jump" else "Talking")
            self.pet.chat_bubble.show_text(text, self.speak_page if self.read_replies.isChecked() else None)
        elif self.read_replies.isChecked():
            self.speak(text)

    def suspend(self):
        self.cancel_request()
        self.stop_voice()
        if self.pet:
            self.pet.chat_bubble.clear()
            self.react()

    def clear_chat(self):
        self.suspend()
        self.offline = OfflineChat()
        self.messages.clear()
        self.exchanges.clear()
        self.last_reply = ""
        self.transcript.clear()
        self.read_button.setEnabled(False)
        self.connection_changed()

    def record(self, user, text, action=None):
        exchange = (user, text, self.nickname.text().strip(), self.address.text().strip())
        self.exchanges.append(exchange)
        self.append_exchange(*exchange)
        if self.message.text().strip() == user:
            self.message.clear()
        self.last_reply = text
        self.read_button.setEnabled(True)
        self.display_bubble(text, action)

    def append_exchange(self, user, text, pet_name, user_name):
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.End)
        for name, message, color in [(user_name or tr("You"), user, "#aac9ed"),
                                     (pet_name or tr("Pet"), text, "#9de1c9")]:
            heading = QTextCharFormat()
            heading.setForeground(QColor(color))
            heading.setFontWeight(600)
            cursor.insertText(name + "\n", heading)
            cursor.insertText(message + "\n\n", QTextCharFormat())
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def local_response(self, text, commands_only):
        result = self.offline.respond(text, locale_code(), self.nickname.text().strip(),
                                      self.address.text(), self.temperament.currentData(), commands_only)
        if result is None:
            return False
        if "pet_name" in result:
            self.nickname.setText(result["pet_name"])
            self.messages.clear()
        if "user_name" in result:
            self.address.setText(result["user_name"])
        action = result.get("action")
        if action in ("mute", "unmute"):
            self.read_replies.setChecked(action == "unmute")
        if action == "jump" and self.pet:
            self.pet.jump()
        self.record(text, result["text"], action)
        return True

    def send(self):
        text = self.message.text().strip()
        if self.reply is not None or not text:
            return
        if len(text) > 8000:
            self.set_chat_status("Please keep messages under 8,000 characters.")
            return
        if self.local_response(text, self.enable_ai.isChecked()):
            self.set_chat_status("Local reply" if self.enable_ai.isChecked() else "Offline")
            return
        self.request_chat(text)

    def provider_changed(self):
        provider = self.provider.currentText()
        self.settings.setValue("companion/provider", provider)
        endpoint, model = PRESETS[provider]
        self.api_key.clear()
        self.endpoint.setText(endpoint)
        self.model.setText(model)
        self.messages.clear()

    def connection_changed(self):
        self.messages.clear()
        self.set_chat_status("AI enabled" if self.enable_ai.isChecked() else "Offline")

    def request_chat(self, text, testing=False):
        if self.reply is not None:
            return
        provider = self.provider.currentText()
        url = chat_url(self.endpoint.text(), provider)
        model = self.model.text().strip()
        key = self.api_key.text().strip()
        if url is None or not model:
            self.set_chat_status("Check API URL and model.")
        elif not key and provider not in ("Custom", "LM Studio", "Ollama"):
            self.set_chat_status("Enter an API key.")
        else:
            user = {"role": "user", "content": text}
            if testing:
                persona = "Reply with OK."
                context = [user]
            else:
                persona = (f"You are a {self.temperament.currentData()} desktop pet named "
                           f"{self.nickname.text().strip() or 'Pet'!r}. Reply in the user's language. "
                           "Use one to three short sentences unless asked for details. "
                           "Use plain text. Don't claim to control the computer.")
                if self.address.text().strip():
                    persona += f" Address the user as {self.address.text().strip()!r}."
                if self.instructions.text().strip():
                    persona += " Personality preference: " + self.instructions.text().strip()
                context = [*self.messages, user]
                self.stop_voice()
                if self.pet:
                    self.pet.typing_preview.clear()
                    self.pet.chat_bubble.thinking()
                    self.react("Thinking")
            request, data = make_request(url, provider, key, model, persona, context)
            self.reply = self.network.post(request, QByteArray(data))
            self.reply.finished.connect(lambda: self.receive(user, provider, testing))
            self.request_timer.start(45000)
            self.busy(True)
            self.set_chat_status("Waiting for {host}…", host=url.host())
            return
        if not testing:
            self.local_response(text, False)

    def busy(self, active):
        for widget in (self.send_button, self.provider, self.api_key, self.endpoint,
                       self.model, self.test_button, self.enable_ai, self.nickname):
            widget.setEnabled(not active)
        self.cancel_button.setVisible(active)
        if self.pet:
            self.compact_send.setVisible(not active)
            self.compact_stop.setVisible(active)

    def cancel_request(self):
        if self.reply is not None:
            self.reply.setProperty("cancelled", True)
            self.reply.abort()

    def timeout_request(self):
        if self.reply is not None:
            self.reply.setProperty("deskpetTimeout", True)
            self.reply.abort()

    def receive(self, user, provider, testing):
        reply, self.reply = self.reply, None
        self.request_timer.stop()
        self.busy(False)
        reply.deleteLater()
        if reply.property("cancelled"):
            if self.pet and not testing:
                self.pet.chat_bubble.clear()
            self.set_chat_status("Cancelled")
            return
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if reply.property("deskpetTimeout"):
            self.set_chat_status("The API took too long to respond.")
        elif code and not 200 <= code < 300:
            self.set_chat_status("The API returned HTTP {code}. Check the URL, model, and key.", code=code)
        elif reply.error() != QNetworkReply.NoError:
            self.set_chat_status("Could not reach the API. Check the endpoint and connection.")
        else:
            try:
                text = read_reply(bytes(reply.readAll()), provider)
            except (ValueError, KeyError, IndexError, AttributeError, TypeError):
                self.set_chat_status("The API did not return a text chat reply.")
            else:
                if testing:
                    self.set_chat_status("Connection successful.")
                else:
                    self.messages = [*self.messages[-18:], user, {"role": "assistant", "content": text[:8000]}]
                    self.record(user["content"], text)
                    self.set_chat_status("Reply received.")
                return
        if not testing:
            self.local_response(user["content"], False)
