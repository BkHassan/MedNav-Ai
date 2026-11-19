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

class AnthropicClient:
    """Hosted API. Needs ANTHROPIC_API_KEY in .env"""
    def __init__(self, model: str):
        import anthropic
        self.model = model
        self.client = anthropic.Anthropic()   # reads the key from the environment
    def complete(self, system: str, user: str, timeout=30) -> str:
        msg = self.client.messages.create(
            model=self.model, max_tokens=300, temperature=0, timeout=timeout,
            system=system, messages=[{"role": "user", "content": user}])
        return msg.content[0].text