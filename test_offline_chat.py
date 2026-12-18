"""Offline dialogue, private pet profiles and provider boundary checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QSettings

from chat_providers import chat_url
from offline_chat import DATA, OfflineChat, PERSONALITIES
from pet_identity import profile_for


class OfflineChatTests(unittest.TestCase):
    def test_command_routing(self):
        chat = OfflineChat()
        for message in ("Can you jump through a black hole?", "Explain the time zone",
                        "How do I mute my phone?", "Tell me a joke"):
            self.assertIsNone(chat.respond(message, commands_only=True))
        for action in ("jump", "mute", "unmute"):
            self.assertEqual(chat.respond(action, commands_only=True)["action"], action)
        self.assertEqual(chat.respond("Call me Alex")["user_name"], "Alex")
        self.assertIn("Mochi", chat.respond("What's your name?", pet_name="Mochi")["text"])

    def test_rename(self):
        chat = OfflineChat()
        for prefix in ("/name ", "Your name is now ", "I'll call you "):
            self.assertEqual(chat.respond(prefix + "Mochi", commands_only=True)["pet_name"], "Mochi")
        chat.respond("change your name")
        self.assertEqual(chat.respond("抹茶")["pet_name"], "抹茶")
        chat.respond("/name")
        chat.respond("/cancel")
        self.assertNotIn("pet_name", chat.respond("test"))
        self.assertNotIn("pet_name", chat.respond("/name " + "A" * 41))

    def test_localization(self):
        chat = OfflineChat()
        for lang, phrase in [("en", "help"), ("ru", "помощь"), ("ja", "ヘルプ"),
                             ("zh_CN", "帮助"), ("zh_TW", "幫助")]:
            self.assertIn("/name", chat.respond(phrase, lang)["text"])
            hello = DATA["intents"]["hello"][lang][0]
            for personality in PERSONALITIES:
                self.assertTrue(chat.respond(hello, lang, personality=personality)["text"])
        self.assertNotEqual(chat.respond("hello"), chat.respond("hello"))

    def test_profile_move_copy_and_save(self):
        with TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / "test.ini"), QSettings.IniFormat)
            original = Path(folder) / "one.deskpet"
            original.write_bytes(b"pet")
            profile = profile_for(settings, original)
            settings.setValue(f"profiles/{profile}/nickname", "Mochi")
            moved = original.rename(original.with_name("two.deskpet"))
            self.assertEqual(profile_for(settings, moved), profile)
            original.write_bytes(moved.read_bytes())
            self.assertNotEqual(profile_for(settings, original), profile)
            replacement = moved.with_suffix(".tmp")
            replacement.write_bytes(b"edited")
            replacement.replace(moved)
            self.assertEqual(profile_for(settings, moved), profile)
            self.assertEqual(settings.value(f"profiles/{profile}/nickname"), "Mochi")
            self.assertEqual(moved.read_bytes(), b"edited")

    def test_urls(self):
        for invalid in ("http://example.org", "https://user:password@example.com",
                        "https://example.org?key=secret", "file:///tmp/key"):
            self.assertIsNone(chat_url(invalid))
        self.assertEqual(chat_url("http://localhost:1234/v1").path(), "/v1/chat/completions")
        self.assertEqual(chat_url("https://example.org/v1", "Claude").path(), "/v1/messages")


if __name__ == "__main__":
    unittest.main()
