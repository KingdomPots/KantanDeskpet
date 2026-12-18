"""Exercise the Companion against local Windows services and a fake chat API."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from PySide6.QtCore import QSettings, Qt, QPoint
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication

from companion import chat_url
from studio import Studio
from typing_preview import Reading, RecentEdits


@contextmanager
def mock_api():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization") or self.headers.get("x-api-key"), payload))
            data = json.dumps({"choices": [{"message": {"content": "Hello Captain"}}]}).encode()
            if self.path.endswith("/messages") and self.headers.get("anthropic-version") == "2023-06-01":
                data = b'{"content":[{"type":"text","text":"Hi from Claude"}]}'
            elif payload["model"] == "invalid-response":
                data = b'{}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            worker.join()


def wait_for_reply(companion):
    for _ in range(150):
        if companion.reply is None:
            return
        QTest.qWait(20)
    raise AssertionError("No local API reply")


def check_companion(mode, settings, endpoint, requests):
    studio = Studio(mode, settings)
    studio.show()
    studio.input.poll = lambda: (0, 0)
    studio.desktop()
    click = QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(5, 5), studio.pet.pos())
    with patch.object(studio.pet, "show_menu") as popup:
        studio.pet.contextMenuEvent(click)
        popup.assert_called_once()
        assert studio.companion is None
    menu = studio.pet.build_menu()
    actions = {item.text(): item for item in menu.actions()}
    assert {"Open chat", "Open Studio", "Quit pet", "Animations", "Voice"} <= actions.keys()
    assert not actions["Typing preview"].isChecked()
    actions["Open chat"].trigger()
    companion = studio.companion
    assert companion.isVisible() and not companion.enable_ai.isChecked()
    assert not companion.expanded and companion.message.isVisible() and not companion.tabs.isVisible()
    assert companion.width() == 320 and companion.height() < 65
    companion.message.setText("draft")
    QTest.keyClick(companion.message, Qt.Key_Return, Qt.ShiftModifier)
    assert "\n" in companion.message.text() and not companion.exchanges
    QTest.mouseClick(companion.expand_button, Qt.LeftButton)
    assert companion.expanded and "draft" in companion.message.text()
    QTest.mouseClick(companion.collapse_button, Qt.LeftButton)
    assert not companion.expanded and "draft" in companion.message.text()
    companion.message.setText("Hello")
    QTest.keyClick(companion.message, Qt.Key_Return)
    assert len(companion.exchanges) == 1 and not companion.message.text()
    companion.message.setText("Hi")
    QTest.keyClick(companion.message, Qt.Key_Enter)
    assert len(companion.exchanges) == 2
    close_menu = studio.pet.build_menu()
    assert close_menu.actions()[0].text() == "Close chat"
    close_menu.actions()[0].trigger()
    assert not companion.isVisible()
    actions["Settings"].trigger()
    assert companion.isVisible() and studio.pet.isVisible()
    assert companion.expanded and companion.tabs.currentWidget() == companion.settings_page
    companion.tabs.setCurrentIndex(0)
    QTest.mouseClick(companion.api_settings_button, Qt.LeftButton)
    assert companion.tabs.currentWidget() == companion.settings_page
    assert companion.endpoint.isVisible() and companion.api_key.isVisible()
    companion.address.setText("Captain")
    assert companion.greeting.text() == "Hi, Captain."
    companion.language.setText("en-US")
    overlay = studio.pet.typing_preview
    assert studio.pet.chat_bubble.isVisible()
    overlay.show_text(overlay.generation, "secret", "")
    assert not overlay.bubble.isVisible()
    studio.pet.chat_bubble.clear()
    overlay.show_text(overlay.generation, "teh ", "teh")
    assert overlay.bubble.isVisible() and "Spelling · the" in overlay.bubble.text()
    overlay.show_text(overlay.generation, "", "")
    assert not overlay.bubble.isVisible() and not overlay.bubble.text()
    assert companion.voices
    companion.speech.setVolume(0)
    states = []
    companion.speech.stateChanged.connect(states.append)
    companion.speak("This is a test of the Deskpet voice.")
    for _ in range(100):
        if QTextToSpeech.Speaking in states:
            break
        QTest.qWait(20)
    assert QTextToSpeech.Speaking in states
    assert not companion.speech.errorString()
    companion.speech.stop()

    companion.tabs.setCurrentIndex(0)
    count = len(requests)
    companion.message.setText("/name Mochi")
    companion.send()
    assert companion.nickname.text() == "Mochi"
    assert studio.pet.chat_bubble.isVisible()
    companion.message.setText("What's your name?")
    companion.send()
    assert "Mochi" in companion.last_reply
    companion.message.setText("Your name is now Yuki")
    companion.send()
    assert companion.nickname.text() == "Yuki"
    companion.provider.setCurrentText('DeepSeek')
    companion.enable_ai.setChecked(True)
    companion.endpoint.setText(endpoint)
    companion.model.setText("test-model")
    companion.api_key.setText("local-fake-key")
    assert len(requests) == count
    companion.test_button.click()
    wait_for_reply(companion)
    assert "Captain" not in repr(requests[-1]) and "Yuki" not in repr(requests[-1])
    assert not companion.messages
    companion.message.setText("Call me Captain")
    companion.send()
    assert len(requests) == count + 1
    for message in ("Hello pet", "Second message"):
        companion.message.setText(message)
        companion.send()
        wait_for_reply(companion)
        assert companion.last_reply == "Hello Captain", companion.chat_status.text()
    path, authorization, payload = requests[-1]
    assert path == "/v1/chat/completions"
    assert authorization == "Bearer local-fake-key"
    assert payload["model"] == "test-model"
    assert "Captain" in payload["messages"][0]["content"]
    assert len(payload["messages"]) == 4
    assert "teh" not in repr(payload)
    assert "Yuki" in payload["messages"][0]["content"]
    assert payload["thinking"]["type"] == "disabled"
    for provider in ("Claude", "OpenAI", "Gemini", "OpenRouter", "Ollama", "LM Studio", "Custom"):
        companion.provider.setCurrentText(provider)
        assert not companion.api_key.text() and not companion.messages
        companion.endpoint.setText(endpoint)
        companion.model.setText("model")
        companion.api_key.setText("local-fake-key")
        companion.message.setText("new prompt")
        companion.send()
        wait_for_reply(companion)
        path, auth, payload = requests[-1]
        if provider == "Claude":
            assert path == "/v1/messages" and auth == "local-fake-key"
            assert len(payload["messages"]) == 1 and "Yuki" in payload["system"]
            assert companion.last_reply == "Hi from Claude"
        else:
            assert len(payload["messages"]) == 2
            assert companion.last_reply == "Hello Captain"
    companion.model.setText("invalid-response")
    companion.message.setText("Tell me a joke")
    companion.send()
    wait_for_reply(companion)
    assert "API did not return" in companion.chat_status.text()
    assert "mouse" in companion.last_reply or "Microchips" in companion.last_reply
    assert not companion.messages
    companion.endpoint.setText("https://example.invalid/v1")
    assert not companion.api_key.text()
    settings.sync()
    assert "local-fake-key" not in Path(settings.fileName()).read_text()
    QTest.keyClick(companion.message, Qt.Key_Escape)
    assert not companion.isVisible()
    studio.show_companion()
    assert not companion.expanded and companion.compact.isVisible()
    studio.pet.move_pet(40, 40)
    QTest.qWait(50)
    assert companion.screen().availableGeometry().contains(companion.frameGeometry())
    for y in (0, companion.screen().availableGeometry().bottom() - studio.pet.height()):
        studio.pet.move_pet(40, y)
        companion.display_bubble("I should not cover your input.")
        QTest.qWait(40)
        assert not studio.pet.chat_bubble.frameGeometry().intersects(companion.frameGeometry())
    actions["Open Studio"].trigger()
    assert studio.isVisible() and not studio.pet.isVisible() and not companion.isVisible()
    studio.desktop()
    with patch.object(studio, "leave", return_value=False):
        actions["Quit pet"].trigger()
        assert studio.isVisible()
    studio.desktop()
    actions["Quit pet"].trigger()
    assert not studio.isVisible() and not studio.pet.isVisible()


def check_edits():
    edits = RecentEdits()
    assert edits.update(Reading((1,), "Existing ")) == ("", "")
    assert edits.update(Reading((1,), "Existing teh")) == ("teh", "")
    assert edits.update(Reading((1,), "Existing teh ")) == ("teh ", "teh")
    assert edits.update(Reading((1,), "Existing teh")) == ("teh", "")
    assert edits.update(Reading((1,), "Exist", after_caret="ing teh")) == ("", "")
    assert edits.update(Reading((2,), "Text in another field")) == ("", "")
    assert edits.update(None) == ("", "")
    assert edits.update(None) is None


if __name__ == "__main__":
    check_edits()
    app = QApplication(["Deskpet Companion tests"])
    assert chat_url("http://example.org/v1") is None
    assert chat_url("https://example.org/v1/chat/completions").path() == "/v1/chat/completions"
    with TemporaryDirectory() as folder, mock_api() as (endpoint, requests):
        settings = QSettings(str(Path(folder)/"companion.ini"), QSettings.IniFormat)
        for mode in ("2D", "Skeletal"):
            check_companion(mode, settings, endpoint, requests)
            print(mode, "desktop Companion, spelling, speech, chat, and settings passed")
