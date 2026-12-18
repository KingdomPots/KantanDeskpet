"""Localized, deterministic command routing with varied offline responses."""
from datetime import datetime
import json
from pathlib import Path
import random
import re

DATA = json.loads(Path(__file__).with_name("dialogue.json").read_text("utf-8"))
PERSONALITIES = ("friendly", "playful", "calm", "shy", "sleepy", "energetic", "tsundere")
COMMANDS = {"name", "identity", "help", "mute", "unmute", "jump", "time", "date"}
ASSIGN = re.compile(r"(?:/name|your name is(?: now)?|i(?:'ll|’ll| will) call you|rename yourself to)\s+(.+)", re.I)
ADDRESS = re.compile(r"(?:call me\s+|зови меня\s+|叫我)(.+)|(.+)と呼んで", re.I)


def normalize(value):
    return " ".join(value.casefold().split()).rstrip("!?.！？。").replace("’", "'")


class OfflineChat:
    def __init__(self):
        self.awaiting_name = False
        self.previous = {}

    def respond(self, text, language="en", pet_name="", user_name="", personality="friendly", commands_only=False):
        def say(key, name=""):
            choices = DATA["responses"][key][language]
            options = [line for line in choices if line != self.previous.get(key)]
            line = random.choice(options or choices)
            self.previous[key] = line
            return line.replace("{name}", name)

        raw = text.strip()
        normalized = normalize(raw)
        intent = next((key for key, locales in DATA["intents"].items()
                       if normalized in map(normalize, locales[language])), None)
        if normalized in ("/help", "/mute", "/unmute", "/jump", "/name"):
            intent = normalized[1:]
        if normalized == "/cancel":
            self.awaiting_name = False
            return {"text": say("help")}
        assignment = ASSIGN.fullmatch(raw)
        address = ADDRESS.fullmatch(raw)
        if assignment or address or (self.awaiting_name and not intent):
            self.awaiting_name = False
            match = assignment or address
            name = (match[1] or match[2] if match else raw).strip(" \"'“”!.。！")
            if not name or len(name) > 40 or not name.isprintable() or name.startswith("/"):
                return {"text": say("name_prompt")}
            if address:
                return {"text": say("user_name_set", name), "user_name": name}
            return {"text": say("name_set", name), "pet_name": name}

        self.awaiting_name = False
        if commands_only and intent not in COMMANDS:
            return None
        if intent == "name" or (intent == "identity" and not pet_name):
            self.awaiting_name = True
            return {"text": say("name_prompt")}
        if intent == "identity":
            return {"text": say(intent, pet_name)}
        if intent in ("mute", "unmute", "jump"):
            return {"text": say(intent), "action": intent}
        if intent in ("time", "date"):
            return {"text": datetime.now().strftime("%H:%M" if intent == "time" else "%Y-%m-%d")}
        if intent == "hello" and personality in PERSONALITIES[1:]:
            intent = "hello_" + personality
        return {"text": say(intent or "fallback")}
