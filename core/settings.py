"""
Luna Core settings. Everything can be overridden in the project's .env file.

Models
------
Luna talks to any OpenAI-compatible server (Strata, Ollama, llama.cpp).

    LLM_FAST_*   the always-on model (GTX 1070 box, later)
    LLM_HEAVY_*  the powerful on-demand model (Strata on the 5060 Ti PC)

Until the 1070 box exists, leave LLM_FAST_URL empty and both modes use Strata.
URLs are the base URL ending in /v1, e.g. http://localhost:8080/v1
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _env(name, default=None):
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _json_env(name):
    raw = _env(name)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        print(f"[settings] {name} is not valid JSON - ignoring it.")
        return {}


def _base_url(url):
    """Accept either .../v1 or .../v1/chat/completions."""
    if not url:
        return None
    url = url.rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]
    return url


# --- Server ------------------------------------------------------------------

# 127.0.0.1 = only this computer. Set 0.0.0.0 (and a token) so the Pi/iPhone can connect.
HOST = _env("LUNA_CORE_HOST", "127.0.0.1")
PORT = int(_env("LUNA_CORE_PORT", "8765"))
TOKEN = _env("LUNA_CORE_TOKEN")  # if set, every request must send it

DATA_DIR = Path(_env("LUNA_DATA_DIR", PROJECT_ROOT / "data"))
DB_PATH = Path(_env("LUNA_DB_PATH", DATA_DIR / "luna.db"))

USER_NAME = _env("LUNA_USER_NAME", "Daniel")
LOCATION = _env("LUNA_LOCATION", "Auckland")
OPENWEATHER_API_KEY = _env("OPENWEATHER_API_KEY")

# Optional push notifications via ntfy (https://ntfy.sh), e.g.
# NTFY_URL=https://ntfy.sh/luna-daniel-7f3k9   (pick a long, unguessable topic)
NTFY_URL = _env("NTFY_URL")


# --- Models ------------------------------------------------------------------

_strata_url = _base_url(_env("STRATA_URL", "http://localhost:8080/v1"))

HEAVY = {
    "name": "heavy",
    "base_url": _base_url(_env("LLM_HEAVY_URL")) or _strata_url,
    "model": _env("LLM_HEAVY_MODEL") or _env("STRATA_MODEL"),
    "api_key": _env("LLM_HEAVY_KEY") or _env("STRATA_API_KEY"),
    "extra": _json_env("LLM_HEAVY_EXTRA"),
}

FAST = {
    "name": "fast",
    "base_url": _base_url(_env("LLM_FAST_URL")) or HEAVY["base_url"],
    "model": _env("LLM_FAST_MODEL") or (None if _env("LLM_FAST_URL") else HEAVY["model"]),
    "api_key": _env("LLM_FAST_KEY") or (None if _env("LLM_FAST_URL") else HEAVY["api_key"]),
    # e.g. LLM_FAST_EXTRA={"think": false} for Qwen3 on Ollama
    "extra": _json_env("LLM_FAST_EXTRA"),
}

LLM_TIMEOUT = int(_env("LLM_TIMEOUT", "120"))
MAX_TOOL_ROUNDS = int(_env("LUNA_MAX_TOOL_ROUNDS", "5"))
HISTORY_MESSAGES = int(_env("LUNA_HISTORY_MESSAGES", "12"))
