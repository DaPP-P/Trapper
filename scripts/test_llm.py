"""
Check that Luna can talk to its AI models, and whether tool calling works.

Run from the project folder (with Strata running):
    venv-win\\Scripts\\python scripts\\test_llm.py

Paste the output back to Claude if anything fails.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import settings  # noqa: E402
from core.llm import LLMError, Provider, strip_think  # noqa: E402


TIME_TOOL = [{
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "Get the current local date and time.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]


def test(config):
    provider = Provider(**config)
    print(f"\n=== {config['name'].upper()} model ===")
    print(f"URL:   {provider.base_url}")
    print(f"Model: {provider.model or '(not set - will use the first one the server lists)'}")
    print(f"Key:   {'set' if provider.api_key else 'not set'}")

    try:
        models = provider.list_models()
        print(f"[ok]   Server reachable. Models it lists: {models}")
        if provider.model and models and provider.model not in models:
            print(f"[warn] '{provider.model}' is not in that list - check STRATA_MODEL / LLM_*_MODEL.")
    except Exception as error:
        print(f"[FAIL] Can't list models: {error}")
        print("       Is Strata running with its API server enabled? Is the URL/port right?")
        return

    try:
        started = time.monotonic()
        reply = provider.chat([{"role": "user", "content": "Reply with exactly: Hello Daniel"}], max_tokens=50)
        seconds = time.monotonic() - started
        print(f"[ok]   Chat works ({seconds:.1f}s): {strip_think(reply.get('content'))!r}")
        if "<think>" in (reply.get("content") or ""):
            print("[note] The model is 'thinking' before answering - slower for voice. "
                  "Luna strips it, but turning thinking off in Strata will be faster.")
    except LLMError as error:
        print(f"[FAIL] Chat failed: {error}")
        return

    try:
        reply = provider.chat([{"role": "user", "content": "What time is it? Use your tool."}],
                              tools=TIME_TOOL, max_tokens=200)
        calls = reply.get("tool_calls") or []
        if calls:
            print(f"[ok]   Tool calling works: {json.dumps(calls[0].get('function'))}")
        else:
            print("[warn] Tool calling: the model answered in text instead of calling the tool:")
            print(f"       {strip_think(reply.get('content'))!r}")
            print("       Reminders/tasks need tool calling - check Strata's tool/function-calling setting.")
    except LLMError as error:
        print(f"[FAIL] Tool calling not supported by this server/model: {error}")


if __name__ == "__main__":
    test(settings.FAST)
    if (settings.HEAVY["base_url"], settings.HEAVY["model"]) != (settings.FAST["base_url"], settings.FAST["model"]):
        test(settings.HEAVY)
    else:
        print("\n(Heavy model uses the same settings as fast - skipped. That's expected until the 1070 box exists.)")
