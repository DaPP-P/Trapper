"""
Alarm scheduler.

Alarms are saved to data/alarms.json, so they survive a reboot of the Pi.
Each alarm is either "once" or "daily". If the Pi was off when an alarm was
due, it is skipped (not rung hours late) and daily alarms move to the next day.
"""

import datetime
import json
import threading
import time
import uuid

import config


LATE_GRACE = datetime.timedelta(minutes=5)

_lock = threading.Lock()
_alarms = []
_on_alarm = None


# --- Persistence -------------------------------------------------------------

def _load():
    global _alarms
    try:
        with open(config.ALARMS_FILE, encoding="utf-8") as f:
            _alarms = json.load(f)
    except FileNotFoundError:
        _alarms = []
    except (json.JSONDecodeError, OSError) as error:
        print(f"[scheduler] Could not read alarms file ({error}); starting empty.")
        _alarms = []


def _save():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp = config.ALARMS_FILE.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(_alarms, f, indent=2)
    temp.replace(config.ALARMS_FILE)


def _parse(alarm):
    return datetime.datetime.fromisoformat(alarm["next"])


# --- Public API --------------------------------------------------------------

def add_alarm(when, repeat="once", label="alarm"):
    """Add an alarm at datetime `when`. repeat: 'once' or 'daily'."""
    alarm = {
        "id": uuid.uuid4().hex[:8],
        "next": when.replace(second=0, microsecond=0).isoformat(),
        "repeat": repeat,
        "label": label,
    }
    with _lock:
        _alarms.append(alarm)
        _save()
    print(f"[scheduler] Added {repeat} {label} for {alarm['next']}")
    return alarm


def ensure_daily(hhmm):
    """Make sure a daily alarm exists at HH:MM (used for LUNA_DAILY_ALARM)."""
    hour, minute = (int(part) for part in hhmm.split(":"))
    with _lock:
        for alarm in _alarms:
            when = _parse(alarm)
            if alarm["repeat"] == "daily" and (when.hour, when.minute) == (hour, minute):
                return alarm

    now = datetime.datetime.now()
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if when <= now:
        when += datetime.timedelta(days=1)
    return add_alarm(when, repeat="daily")


def list_alarms(label=None):
    with _lock:
        alarms = [a for a in _alarms if label is None or a["label"] == label]
        return sorted(alarms, key=_parse)


def next_alarm(label="alarm"):
    alarms = list_alarms(label)
    return alarms[0] if alarms else None


def cancel_all(label=None):
    with _lock:
        before = len(_alarms)
        _alarms[:] = [a for a in _alarms if label is not None and a["label"] != label]
        removed = before - len(_alarms)
        _save()
    return removed


# --- Loop --------------------------------------------------------------------

def _due_alarms(now):
    due = []
    with _lock:
        changed = False
        for alarm in list(_alarms):
            when = _parse(alarm)
            if now < when:
                continue

            too_late = now - when > LATE_GRACE
            if not too_late:
                due.append(dict(alarm))
            else:
                print(f"[scheduler] Skipping missed {alarm['label']} from {alarm['next']}")

            if alarm["repeat"] == "daily":
                while when <= now:
                    when += datetime.timedelta(days=1)
                alarm["next"] = when.isoformat()
            else:
                _alarms.remove(alarm)
            changed = True

        if changed:
            _save()
    return due


def _loop():
    while True:
        try:
            for alarm in _due_alarms(datetime.datetime.now()):
                if _on_alarm:
                    threading.Thread(target=_on_alarm, args=(alarm,), daemon=True).start()
        except Exception as error:  # keep the scheduler alive no matter what
            print(f"[scheduler] Error: {error}")
        time.sleep(1)


def start(on_alarm):
    """Load saved alarms and start checking them every second."""
    global _on_alarm
    _on_alarm = on_alarm
    _load()
    print(f"[scheduler] {len(_alarms)} saved alarm(s) loaded.")
    threading.Thread(target=_loop, daemon=True).start()
