"""
Background loop that fires due reminders.

Also sends the morning email digest once a day (see digest.py).

When a reminder is due it is recorded in the notifications table (the Pi and
the web app poll this) and, if NTFY_URL is set, pushed to your phone.
"""

import datetime
import threading
import time

import requests

from core import db, settings


CHECK_EVERY_SECONDS = 15
LATE_GRACE = datetime.timedelta(hours=1)
STEP = {"daily": datetime.timedelta(days=1), "weekly": datetime.timedelta(weeks=1)}


def push(title, message):
    if not settings.NTFY_URL:
        return
    try:
        requests.post(settings.NTFY_URL, data=message.encode("utf-8"),
                      headers={"Title": title, "Tags": "bell"}, timeout=10)
    except requests.RequestException as error:
        print(f"[notifier] ntfy push failed: {error}")


def check_due(now=None):
    """Fire every reminder that is due. Returns the reminders fired."""
    now = now or db.now()
    fired = []

    for reminder in db.pending_reminders():
        due = datetime.datetime.fromisoformat(reminder["due_at"])
        if due > now:
            break  # sorted by time, so nothing later is due

        if now - due <= LATE_GRACE:
            db.add_notification("reminder", reminder["text"])
            push("Luna reminder", reminder["text"])
            fired.append(reminder)
            print(f"[notifier] Reminder: {reminder['text']}")
        else:
            print(f"[notifier] Skipped missed reminder from {reminder['due_at']}: {reminder['text']}")

        step = STEP.get(reminder["repeat"])
        if step:
            while due <= now:
                due += step
            db.mark_reminder_fired(reminder["id"], next_due=due.isoformat())
        else:
            db.mark_reminder_fired(reminder["id"])

    return fired


def _loop():
    from core import digest  # imported here to avoid a circular import

    while True:
        try:
            check_due()
        except Exception as error:
            print(f"[notifier] Error: {error}")
        # The digest can take a minute (news + AI), so it runs on its own thread.
        threading.Thread(target=digest.maybe_send, daemon=True, name="luna-digest").start()
        time.sleep(CHECK_EVERY_SECONDS)


def start():
    threading.Thread(target=_loop, daemon=True, name="luna-notifier").start()
