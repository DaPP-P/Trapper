"""
Tools the AI model can call. Each returns a dict that is sent back to the model,
so it only says "done" when the database actually confirms it.
"""

import datetime
import json

import requests

from core import db, hevy, settings


def _parse_due(value):
    """ISO 8601 -> aware datetime in local time. Naive times are treated as local."""
    when = datetime.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.astimezone()  # interpret as local time
    return when.astimezone().replace(second=0, microsecond=0)


def _friendly(when):
    return when.strftime("%A %d %B at %I:%M %p").replace(" 0", " ")


# --- Implementations ---------------------------------------------------------

def get_current_time():
    current = db.now()
    return {"now": current.isoformat(), "spoken": _friendly(current)}


def add_reminder(text, due_at, repeat="none"):
    try:
        when = _parse_due(due_at)
    except ValueError:
        return {"ok": False, "error": f"Could not read the time '{due_at}'. Use ISO 8601."}
    if when <= db.now():
        return {"ok": False, "error": f"{when.isoformat()} is in the past."}
    if repeat not in ("none", "daily", "weekly"):
        repeat = "none"
    reminder = db.add_reminder(text, when.isoformat(), repeat)
    return {"ok": True, "reminder": reminder, "spoken_time": _friendly(when)}


def list_reminders():
    return {"ok": True, "reminders": [
        {**r, "spoken_time": _friendly(_parse_due(r["due_at"]))} for r in db.pending_reminders()
    ]}


def cancel_reminder(id):
    changed = db.cancel_reminder(int(id))
    return {"ok": bool(changed), "error": None if changed else f"No pending reminder with id {id}."}


def add_task(title, notes=None, due_date=None):
    if due_date:
        try:
            due_date = datetime.date.fromisoformat(str(due_date)[:10]).isoformat()
        except ValueError:
            return {"ok": False, "error": f"Could not read the date '{due_date}'. Use YYYY-MM-DD."}
    return {"ok": True, "task": db.add_task(title, notes, due_date)}


def list_tasks(include_done=False):
    return {"ok": True, "tasks": db.list_tasks(bool(include_done))}


def complete_task(id):
    changed = db.complete_task(int(id))
    return {"ok": bool(changed), "error": None if changed else f"No open task with id {id}."}


def remember(content, category="fact"):
    return {"ok": True, "memory": db.add_memory(content, category)}


def forget(id):
    changed = db.delete_memory(int(id))
    return {"ok": bool(changed), "error": None if changed else f"No memory with id {id}."}


def get_weather(location=None):
    location = location or settings.LOCATION
    if not settings.OPENWEATHER_API_KEY:
        return {"ok": False, "error": "No OPENWEATHER_API_KEY in .env"}
    params = {"q": location, "units": "metric", "appid": settings.OPENWEATHER_API_KEY}
    try:
        now = requests.get("https://api.openweathermap.org/data/2.5/weather",
                           params=params, timeout=10).json()
    except requests.RequestException as error:
        return {"ok": False, "error": str(error)}
    if str(now.get("cod")) != "200":
        return {"ok": False, "error": now.get("message", "weather lookup failed")}
    return {
        "ok": True,
        "location": location,
        "description": now["weather"][0]["description"],
        "temp_c": round(now["main"]["temp"]),
        "feels_like_c": round(now["main"]["feels_like"]),
        "high_c": round(now["main"]["temp_max"]),
        "low_c": round(now["main"]["temp_min"]),
    }


def get_workouts(days=7):
    try:
        return {"ok": True, **hevy.weekly_summary(int(days))}
    except hevy.HevyError as error:
        return {"ok": False, "error": str(error)}


# --- Schemas sent to the model -----------------------------------------------

def _fn(name, description, properties=None, required=None):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
        },
    }


TOOLS = [
    _fn("get_current_time", "Get the current local date and time."),
    _fn("add_reminder",
        "Create a reminder that notifies the user at a specific time.",
        {
            "text": {"type": "string", "description": "What to remind the user about"},
            "due_at": {"type": "string",
                       "description": "When, as ISO 8601 local time with offset, e.g. 2026-12-04T07:30:00+13:00"},
            "repeat": {"type": "string", "enum": ["none", "daily", "weekly"]},
        },
        ["text", "due_at"]),
    _fn("list_reminders", "List upcoming reminders with their ids."),
    _fn("cancel_reminder", "Cancel a reminder by id.",
        {"id": {"type": "integer"}}, ["id"]),
    _fn("add_task", "Add a to-do item to the user's task list.",
        {
            "title": {"type": "string"},
            "notes": {"type": "string"},
            "due_date": {"type": "string", "description": "YYYY-MM-DD, optional"},
        },
        ["title"]),
    _fn("list_tasks", "List the user's tasks with their ids.",
        {"include_done": {"type": "boolean"}}),
    _fn("complete_task", "Mark a task as done by id.",
        {"id": {"type": "integer"}}, ["id"]),
    _fn("remember",
        "Save a lasting fact about the user (preferences, people, projects, routines). "
        "Use when the user tells you something worth remembering.",
        {
            "content": {"type": "string", "description": "The fact, as a short sentence"},
            "category": {"type": "string",
                         "enum": ["fact", "preference", "project", "person", "routine"]},
        },
        ["content"]),
    _fn("forget", "Delete a saved memory by id.", {"id": {"type": "integer"}}, ["id"]),
    _fn("get_workouts",
        "Get the user's gym workouts from the Hevy app for the last N days "
        "(title, date, duration, exercises, sets, volume).",
        {"days": {"type": "integer", "description": "How many days back, default 7"}}),
    _fn("get_weather", "Get the current weather.",
        {"location": {"type": "string", "description": "City, defaults to the user's home"}}),
]

_IMPLEMENTATIONS = {
    "get_current_time": get_current_time,
    "add_reminder": add_reminder,
    "list_reminders": list_reminders,
    "cancel_reminder": cancel_reminder,
    "add_task": add_task,
    "list_tasks": list_tasks,
    "complete_task": complete_task,
    "remember": remember,
    "forget": forget,
    "get_weather": get_weather,
    "get_workouts": get_workouts,
}


def run_tool(name, arguments):
    """Run a tool by name. arguments may be a dict or a JSON string."""
    function = _IMPLEMENTATIONS.get(name)
    if function is None:
        return {"ok": False, "error": f"Unknown tool {name}"}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return {"ok": False, "error": "Arguments were not valid JSON"}
    try:
        return function(**(arguments or {}))
    except TypeError as error:
        return {"ok": False, "error": f"Bad arguments: {error}"}
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}
