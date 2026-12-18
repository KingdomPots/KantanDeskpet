"""Exercise the Companion against local Windows services and a fake chat API."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from PySide6.QtCore import QSettings, Qt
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
            requests.append((self.path, self.headers.get("Authorization"), payload))
            data = json.dumps({"choices": [{"message": {"content": "Hello Captain"}}]}).encode()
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


def check_speech(companion):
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


def check_companion(mode, settings, endpoint, requests):
    studio = Studio(mode, settings)
    studio.show()
    studio.input.poll = lambda: (0, 0)
    studio.desktop()
    menu = studio.pet.build_menu()
    submenu = menu.actions()[0].menu()
    chat, preferences, preview = submenu.actions()
    assert chat.text() == "Chat…" and preview.isCheckable() and not preview.isChecked()
    preferences.trigger()
    companion = studio.companion
    assert companion.isVisible() and studio.pet.isVisible()
    assert companion.tabs.currentWidget() == companion.settings_page
    chat.trigger()
    assert companion.tabs.currentIndex() == 0
    QTest.mouseClick(companion.api_settings_button, Qt.LeftButton)
    assert companion.tabs.currentWidget() == companion.settings_page
    assert companion.endpoint.isVisible() and companion.api_key.isVisible()
    companion.address.setText("Captain")
    assert companion.greeting.text() == "Hi, Captain."
    companion.language.setText("en-US")
    overlay = studio.pet.typing_preview
    if os.name == "nt":  # spelling.py uses the Windows Spell Checking API
        overlay.show_text(overlay.generation, "teh ", "teh")
        assert overlay.bubble.isVisible() and "Spelling · the" in overlay.bubble.text()
    overlay.show_text(overlay.generation, "", "")
    assert not overlay.bubble.isVisible() and not overlay.bubble.text()
    if os.name == "nt":  # other systems may have no speech engine installed
        check_speech(companion)

    companion.tabs.setCurrentIndex(0)
    companion.endpoint.setText(endpoint)
    companion.model.setText("test-model")
    companion.api_key.setText("local-fake-key")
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
    companion.endpoint.setText("https://example.invalid/v1")
    assert not companion.api_key.text()
    settings.sync()
    assert "local-fake-key" not in Path(settings.fileName()).read_text()
    companion.close()
    studio.edit()
    studio.close()


def test_recent_edits():
    edits = RecentEdits()
    assert edits.update(Reading((1,), "Existing ")) == ("", "")
    assert edits.update(Reading((1,), "Existing teh")) == ("teh", "")
    assert edits.update(Reading((1,), "Existing teh ")) == ("teh ", "teh")
    assert edits.update(Reading((1,), "Existing teh")) == ("teh", "")
    assert edits.update(Reading((1,), "Exist", after_caret="ing teh")) == ("", "")
    assert edits.update(Reading((2,), "Text in another field")) == ("", "")
    assert edits.update(None) == ("", "")
    assert edits.update(None) is None


def test_chat_url():
    assert chat_url("http://example.org/v1") is None
    assert chat_url("https://example.org/v1/chat/completions").path() == "/v1/chat/completions"


def test_companion(qapp, tmp_path):
    with mock_api() as (endpoint, requests):
        settings = QSettings(str(tmp_path/"companion.ini"), QSettings.IniFormat)
        for mode in ("2D", "Skeletal"):
            check_companion(mode, settings, endpoint, requests)
            print(mode, "desktop Companion, spelling, speech, chat, and settings passed")


if __name__ == "__main__":
    test_recent_edits()
    test_chat_url()
    app = QApplication(["Deskpet Companion tests"])
    with TemporaryDirectory() as folder:
        test_companion(app, Path(folder))
