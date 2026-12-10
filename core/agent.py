"""
The conversation loop: build the prompt, let the model call tools, return a reply.
"""

import json

from core import db, settings, tools
from core.llm import LLMError, router, strip_think


SYSTEM_PROMPT = """You are {assistant}, {user}'s personal assistant. You run privately on {user}'s own devices: your voice speaker in their room (also called {assistant}), the always-on server {server}, and their phone {phone}.

Current local time: {now}
Home location: {location}

How to behave:
- Replies are often spoken aloud, so keep them short and natural: one to three sentences, no markdown, no lists unless asked.
- Use your tools for reminders, tasks, memories, weather, the time and gym workouts (Hevy). Never say something was saved, set or done unless the tool result says "ok": true. If a tool fails, say so plainly.
- When calling add_reminder, give due_at as ISO 8601 local time with the offset shown above. If the user doesn't give a time precise enough to set it, ask.
- When {user} tells you something lasting about themselves (preferences, people, projects, routines), save it with the remember tool.
- If you don't know something, say so.

What you know about {user}:
{memories}"""


def _system_message(user_text):
    memories = db.relevant_memories(user_text)
    memory_lines = "\n".join(f"- [{m['id']}] {m['content']}" for m in memories) or "- Nothing saved yet."
    now = db.now()
    return {
        "role": "system",
        "content": SYSTEM_PROMPT.format(
            user=settings.USER_NAME,
            assistant=settings.ASSISTANT_NAME,
            server=settings.SERVER_NAME,
            phone=settings.PHONE_NAME,
            now=f"{now.strftime('%A %d %B %Y, %H:%M')} (UTC{now.strftime('%z')[:3]}:{now.strftime('%z')[3:]})",
            location=settings.LOCATION,
            memories=memory_lines,
        ),
    }


def _tools_unsupported(error):
    text = str(error).lower()
    return "tool" in text and any(code in text for code in ("400", "422", "not support"))


def chat(message, mode="auto", conversation="default"):
    """
    Handle one user message. Returns:
        {"reply": str, "model": "fast"/"heavy", "tools_used": [...], "note": str or None}
    """
    provider, note = router.pick(mode)

    messages = [_system_message(message)]
    messages += db.recent_messages(conversation, settings.HISTORY_MESSAGES)
    messages.append({"role": "user", "content": message})

    tools_used = []
    use_tools = True
    reply = None

    try:
        for _ in range(settings.MAX_TOOL_ROUNDS + 1):
            try:
                response = provider.chat(messages, tools=tools.TOOLS if use_tools else None)
            except LLMError as error:
                if use_tools and _tools_unsupported(error):
                    use_tools = False
                    note = "This model doesn't support tool calling, so I can't change reminders or tasks with it."
                    continue
                raise

            tool_calls = response.get("tool_calls") or []
            if not tool_calls:
                reply = strip_think(response.get("content"))
                break

            messages.append({
                "role": "assistant",
                "content": response.get("content") or "",
                "tool_calls": tool_calls,
            })
            for call in tool_calls:
                name = call.get("function", {}).get("name")
                arguments = call.get("function", {}).get("arguments", {})
                result = tools.run_tool(name, arguments)
                tools_used.append({"tool": name, "arguments": arguments, "result": result})
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", name),
                    "name": name,
                    "content": json.dumps(result, default=str),
                })
        else:
            reply = "Sorry, I got stuck working that out."
    except LLMError as error:
        print(f"[agent] {error}")
        return {"reply": "I can't reach my language model right now.", "model": provider.name,
                "tools_used": tools_used, "note": str(error)}

    reply = reply or "Done."
    db.add_message("user", message, conversation)
    db.add_message("assistant", reply, conversation)
    return {"reply": reply, "model": provider.name, "tools_used": tools_used, "note": note}
