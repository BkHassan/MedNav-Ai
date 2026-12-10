import os, requests

class OllamaClient:
    """Local model, free. Install Ollama, then: ollama pull <model>"""
    def __init__(self, model: str, url="http://localhost:11434"):
        self.model, self.url = model, url
    def complete(self, system: str, user: str, timeout=30) -> str:
        r = requests.post(f"{self.url}/api/chat", timeout=timeout, json={
            "model": self.model, "stream": False, "format": "json",
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["message"]["content"]

class GeminiClient:
    """Hosted API (Google). Needs GEMINI_API_KEY and GEMINI_MODEL in .env, never in Git.

    REST generateContent. The key goes in a header, so it never appears in a URL
    or in an error message. No temperature: recent Gemini models ignore it.
    """
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or os.environ.get("GEMINI_MODEL", "").strip()
        self._key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.model or not self._key:
            raise ValueError("GeminiClient needs GEMINI_MODEL and GEMINI_API_KEY")

    def complete(self, system: str, user: str, timeout=30) -> str:
        r = requests.post(self.URL.format(model=self.model), timeout=timeout,
                          headers={"x-goog-api-key": self._key}, json={
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}]})
        r.raise_for_status()
        try:
            data = r.json()
        except ValueError:
            raise RuntimeError("Gemini: answer is not JSON") from None
        candidates = data.get("candidates") or []
        if not candidates:   # prompt blocked: promptFeedback.blockReason
            reason = (data.get("promptFeedback") or {}).get("blockReason")
            raise RuntimeError(f"Gemini: no answer ({reason})")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))

class AnthropicClient:
    """Hosted API. Needs ANTHROPIC_API_KEY in .env"""
    def __init__(self, model: str):
        import anthropic
        self.model = model
        self.client = anthropic.Anthropic()   # reads the key from the environment
    def complete(self, system: str, user: str, timeout=30) -> str:
        # No temperature: recent models refuse it. Only text blocks are kept.
        msg = self.client.messages.create(
            model=self.model, max_tokens=300, timeout=timeout,
            system=system, messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if b.type == "text")
