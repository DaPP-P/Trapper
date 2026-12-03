"""
Model access. Luna only ever talks to an OpenAI-compatible /v1 API, so the
model behind it (Strata/Gyro, Ollama/Qwen, llama.cpp ...) can be swapped by
changing .env - nothing else in Luna needs to know.
"""

import re
import time

import requests

from core import settings


class LLMError(Exception):
    pass


THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def strip_think(text):
    """Remove Qwen-style <think>...</think> blocks from a reply."""
    return THINK_RE.sub("", text or "").strip()


class Provider:
    def __init__(self, name, base_url, model=None, api_key=None, extra=None):
        self.name = name
        self.base_url = (base_url or "").rstrip("/")
        self.model = model
        self.api_key = api_key
        self.extra = extra or {}
        self._up_cache = (0.0, False)

    def _headers(self):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def list_models(self, timeout=5):
        resp = requests.get(f"{self.base_url}/models", headers=self._headers(), timeout=timeout)
        resp.raise_for_status()
        return [m.get("id") for m in resp.json().get("data", [])]

    def is_up(self):
        """Quick reachability check, cached for 15 seconds."""
        checked_at, up = self._up_cache
        if time.monotonic() - checked_at < 15:
            return up
        try:
            models = self.list_models(timeout=2)
            if not self.model and models:
                self.model = models[0]
            up = True
        except Exception:
            up = False
        self._up_cache = (time.monotonic(), up)
        return up

    def chat(self, messages, tools=None, max_tokens=800, temperature=0.3):
        """Send a chat request. Returns the assistant message dict."""
        if not self.model:
            try:
                models = self.list_models()
                self.model = models[0] if models else None
            except Exception as error:
                raise LLMError(f"{self.name} model is unreachable: {error}") from error
        if not self.model:
            raise LLMError(f"{self.name}: no model configured and none listed by the server")

        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            **self.extra,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        try:
            resp = requests.post(f"{self.base_url}/chat/completions", headers=self._headers(),
                                 json=body, timeout=settings.LLM_TIMEOUT)
        except requests.RequestException as error:
            self._up_cache = (time.monotonic(), False)
            raise LLMError(f"{self.name} model is unreachable: {error}") from error

        if resp.status_code >= 400:
            raise LLMError(f"{self.name} model returned {resp.status_code}: {resp.text[:300]}")

        try:
            return resp.json()["choices"][0]["message"]
        except (ValueError, KeyError, IndexError) as error:
            raise LLMError(f"{self.name} model sent an unexpected reply: {resp.text[:300]}") from error

    def describe(self):
        return {"name": self.name, "url": self.base_url, "model": self.model, "up": self.is_up()}


class Router:
    """Chooses the fast (always-on) or heavy (on-demand) model."""

    def __init__(self, fast, heavy):
        self.fast = fast
        self.heavy = heavy

    def pick(self, mode="auto"):
        """Returns (provider, note). note explains any fallback."""
        if mode == "heavy":
            if self.heavy.is_up():
                return self.heavy, None
            return self.fast, "The big model isn't running, so I used the fast one."
        if self.fast.is_up():
            return self.fast, None
        if self.heavy.is_up():
            return self.heavy, None
        return self.fast, "No model is reachable right now."

    def status(self):
        return {"fast": self.fast.describe(), "heavy": self.heavy.describe()}


router = Router(Provider(**settings.FAST), Provider(**settings.HEAVY))
