"""Shared Deskpet companion window with local speech, practice and API chat."""
import json

from PySide6.QtCore import QByteArray, QLocale, QTimer, QUrl, Qt
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from ui_icons import ICON_SIZE, command_button as button, icon
from localization import tr, bind, on_language_change

def chat_url(value):
    url = QUrl(value.strip())
    if (not url.isValid() or not url.host() or url.userInfo() or url.hasFragment()
            or url.hasQuery()):
        return None
    local = url.host().lower() in {"localhost", "127.0.0.1", "::1"}
    if url.scheme() != "https" and not (local and url.scheme() == "http"):
        return None
    path = url.path().rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    url.setPath(path)
    return url


class Companion(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent, Qt.Tool)
        self.settings = settings
        bind(self, "setWindowTitle", "Deskpet Companion")
        self.resize(600, 520)
        self.setMinimumSize(320, 360)
        self.messages = []
        self.exchanges = []
        self.last_reply = ""
        self.chat_target = None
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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.build_chat()
        self.build_settings()
        self.tabs.setIconSize(ICON_SIZE)
        self.tabs.currentChanged.connect(self.update_tab_icons)
        self.update_tab_icons(self.tabs.currentIndex())
        self.greet()
        self._status_key = "API setup required."
        self._status_args = {}
        on_language_change(self, self.refresh_language)

    def refresh_language(self):
        self.greet()
        self.tabs.setTabText(0, tr("Chat"))
        self.tabs.setTabText(1, tr("Settings"))
        self.message.setPlaceholderText(tr("Message your pet"))
        if self._status_key is not None:
            self.chat_status.setText(tr(self._status_key).format(**self._status_args))
        self._refresh_settings_labels()
        self.transcript.setPlainText("\n".join(
            tr("You\n{user}\n\nPet\n{reply}\n").format(user=user, reply=reply)
            for user, reply in self.exchanges))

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
        layout = self.tab("Chat")
        self.greeting = QLabel()
        self.greeting.setObjectName("sectionTitle")
        self.greeting.setTextFormat(Qt.PlainText)
        self.greeting.setWordWrap(True)
        layout.addWidget(self.greeting)
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        layout.addWidget(self.transcript, 1)
        self.message = QLineEdit()
        self.message.setPlaceholderText(tr("Message your pet"))
        self.message.setMaxLength(8000)
        self.message.returnPressed.connect(self.send)
        layout.addWidget(self.message)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.send_button = button("Send", self.send, row, "send", tooltip="Send message (Enter)", color="#182d27")
        self.send_button.setObjectName("primary")
        self.read_button = button("Read reply", lambda: self.speak(self.last_reply), row, "volume-2", compact=True)
        self.read_button.setEnabled(False)
        self.reset_button = button("New chat", self.clear_chat, row, "plus", compact=True)
        self.chat_status = QLabel(tr("API setup required."))
        self.chat_status.setWordWrap(True)
        self.chat_status.setObjectName("viewStatus")
        footer = QHBoxLayout()
        layout.addLayout(footer)
        footer.addWidget(self.chat_status, 1)
        self.api_settings_button = button("API settings", self.open_api_settings, footer, "key-round")

    def open_api_settings(self):
        self.tabs.setCurrentWidget(self.settings_page)
        self.endpoint.setFocus()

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
        self.endpoint = self.field(form, "API URL", "endpoint",
                                   placeholder="https://provider.example/v1")
        self.model = self.field(form, "Model", "model", placeholder="Provider model ID")
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        bind(self.api_key, "setPlaceholderText", "Session only")
        bind(self.api_key, "setToolTip", "Enter the API key for this provider. Local servers may accept a blank key.")
        bind(self.endpoint, "setToolTip", "Provider base URL. Use HTTPS for remote providers or HTTP for localhost.")
        bind(self.model, "setToolTip", "Enter the exact model ID from your provider.")
        self._add_form_row(form, "API key", self.api_key)
        self.endpoint.textChanged.connect(self.api_key.clear)
        form = self.settings_section(layout, "Preferences")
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
        index = self.voice.findData(self.settings.value("companion/voice", ""))
        self.voice.setCurrentIndex(max(0, index))
        self.voice.currentIndexChanged.connect(
            lambda: self.settings.setValue("companion/voice", self.voice.currentData())
        )
        self._add_form_row(form, "Voice", self.voice)
        self.read_replies = QCheckBox("Read chat replies aloud")
        self.read_replies.setChecked(self.settings.value("companion/readReplies", False, type=bool))
        self.read_replies.toggled.connect(
            lambda value: self.settings.setValue("companion/readReplies", value)
        )
        bind(self.read_replies, "setText", "Read chat replies aloud")
        form.addRow(self.read_replies)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.test_voice_button = button("Test voice", lambda: self.speak(self.greeting.text()), row, "volume-2")
        self.stop_speech_button = button("Stop speech", self.speech.stop, row, "volume-x", compact=True)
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
        self.address.setPlaceholderText(tr("Name or nickname"))
        self.instructions.setPlaceholderText(tr("Friendly, concise, encouraging"))
        self.endpoint.setPlaceholderText(tr("https://provider.example/v1"))
        self.model.setPlaceholderText(tr("Provider model ID"))
        self.api_key.setPlaceholderText(tr("Session only"))
        self.voice.setItemText(0, tr("System default"))

    def field(self, form, label, key, default="", placeholder=""):
        box = QLineEdit(self.settings.value(f"companion/{key}", default, type=str))
        box.setMaxLength(1000)
        box.textChanged.connect(lambda value: self.settings.setValue(f"companion/{key}", value))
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

    def greet(self):
        name = self.address.text().strip()
        self.greeting.setText(tr("Hi, {name}.").format(name=name) if name else tr("Hi there."))

    def speak(self, text):
        if not text.strip():
            return
        if self.speech.state() == QTextToSpeech.Error:
            message = self.speech.errorString() or tr("A system voice is unavailable.")
            self.speech_status.setText(message)
            self._status_key = None
            self.chat_status.setText(message)
            return
        self.speech.stop()
        voice = self.voices.get(self.voice.currentData(), self.default_voice)
        if voice.name():
            self.speech.setVoice(voice)
        self.speech.say(text.strip())

    def clear_chat(self):
        self.messages.clear()
        self.exchanges.clear()
        self.last_reply = ""
        self.transcript.clear()
        self.read_button.setEnabled(False)
        self.chat_status.clear()
        self._status_key = None

    def send(self):
        text = self.message.text().strip()
        if self.reply is not None or not text:
            return
        url = chat_url(self.endpoint.text())
        model = self.model.text().strip()
        if url is None or not model:
            self.set_chat_status("Check API URL and model.")
            return
        target = (url.toString(), model)
        if target != self.chat_target:
            self.clear_chat()
            self.chat_target = target
        persona = "You are the user's friendly desktop pet. Reply conversationally."
        name = self.address.text().strip()
        if name:
            persona += f" The user likes to be addressed as {name!r}."
        if self.instructions.text().strip():
            persona += " Personality preference: " + self.instructions.text().strip()
        user = {"role": "user", "content": text}
        payload = {"model": model, "messages": [
            {"role": "system", "content": persona}, *self.messages[-20:], user,
        ]}
        request = QNetworkRequest(url)
        request.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        key = self.api_key.text().strip()
        if key:
            request.setRawHeader(b"Authorization", b"Bearer " + key.encode("utf-8"))
        self.reply = self.network.post(request, QByteArray(json.dumps(payload).encode("utf-8")))
        self.reply.finished.connect(lambda: self.receive(user))
        self.request_timer.start(45000)
        self.send_button.setEnabled(False)
        self.reset_button.setEnabled(False)
        self.set_chat_status("Waiting for {host}…", host=url.host())

    def timeout_request(self):
        if self.reply is not None:
            self.reply.setProperty("deskpetTimeout", True)
            self.reply.abort()

    def receive(self, user):
        reply = self.reply
        self.reply = None
        self.request_timer.stop()
        self.send_button.setEnabled(True)
        self.reset_button.setEnabled(True)
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        raw = bytes(reply.readAll())
        error = reply.error()
        timed_out = reply.property("deskpetTimeout")
        reply.deleteLater()
        if timed_out:
            self.set_chat_status("The API took too long to respond.")
            return
        if code and not 200 <= code < 300:
            self.set_chat_status("The API returned HTTP {code}. Check the URL, model, and key.", code=code)
            return
        if error != QNetworkReply.NoError:
            self.set_chat_status("Could not reach the API. Check the endpoint and connection.")
            return
        try:
            text = json.loads(raw)["choices"][0]["message"]["content"].strip()
            if not text:
                raise ValueError("Empty reply")
        except (ValueError, KeyError, IndexError, AttributeError, TypeError):
            self.set_chat_status("The API did not return a text chat reply.")
            return
        self.messages = [*self.messages[-18:], user, {"role": "assistant", "content": text}]
        self.exchanges.append((user["content"], text))
        self.transcript.appendPlainText(tr("You\n{user}\n\nPet\n{reply}\n").format(user=user['content'], reply=text))
        if self.message.text().strip() == user["content"]:
            self.message.clear()
        self.last_reply = text
        self.read_button.setEnabled(True)
        self.set_chat_status("Reply received.")
        if self.read_replies.isChecked():
            self.speak(text)
