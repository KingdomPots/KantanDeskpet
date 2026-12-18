"""Provider defaults and the two supported text chat protocols."""
import json
from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkRequest

PRESETS = {
    "DeepSeek": ("https://api.deepseek.com", "deepseek-flash"),
    "OpenAI": ("https://api.openai.com/v1", "gpt-4.1-mini"),
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite"),
    "Claude": ("https://api.anthropic.com/v1", "claude-haiku-5-5"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "openrouter/auto"),
    "Ollama": ("http://localhost:11434/v1", ""),
    "LM Studio": ("http://localhost:1234/v1", ""),
    "Custom": ("", ""),
}


def chat_url(value, provider="Custom"):
    url = QUrl(value.strip())
    if not url.isValid() or not url.host() or url.userInfo() or url.hasFragment() or url.hasQuery():
        return None
    local = url.host().lower() in {"localhost", "127.0.0.1", "::1"}
    if url.scheme() != "https" and not (local and url.scheme() == "http"):
        return None
    path = url.path().rstrip("/")
    suffix = "/messages" if provider == "Claude" else "/chat/completions"
    if not path.endswith(suffix):
        path += suffix
    url.setPath(path)
    return url


def make_request(url, provider, key, model, persona, messages):
    request = QNetworkRequest(url)
    request.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
    payload = {"model": model, "messages": messages}
    if provider == "Claude":
        payload.update(system=persona, max_tokens=512)
        request.setRawHeader(b"anthropic-version", b"2023-06-01")
        request.setRawHeader(b"x-api-key", key.encode())
    else:
        payload["messages"] = [{"role": "system", "content": persona}, *messages]
        if key:
            request.setRawHeader(b"Authorization", b"Bearer " + key.encode())
        if provider == "DeepSeek":
            payload["thinking"] = {"type": "disabled"}
    return request, json.dumps(payload).encode()


def read_reply(raw, provider):
    data = json.loads(raw)
    if provider == "Claude":
        text = "\n".join(part["text"] for part in data["content"] if part["type"] == "text")
    else:
        text = data["choices"][0]["message"]["content"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty reply")
    return text.strip()
