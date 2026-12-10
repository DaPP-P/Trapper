"""
SQLite storage - the source of truth for reminders, tasks, memories and
conversation history. The AI model never "remembers" anything itself.
"""

import datetime
import sqlite3
import threading

from core import settings


_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    text          TEXT NOT NULL,
    due_at        TEXT NOT NULL,             -- ISO 8601 with UTC offset
    repeat        TEXT NOT NULL DEFAULT 'none',  -- none | daily | weekly
    status        TEXT NOT NULL DEFAULT 'pending', -- pending | done | cancelled
    created_at    TEXT NOT NULL,
    last_fired_at TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    notes      TEXT,
    due_date   TEXT,                         -- YYYY-MM-DD or NULL
    done       INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    done_at    TEXT
);

CREATE TABLE IF NOT EXISTS memories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    content    TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT 'fact',  -- fact | preference | project | person | routine
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation TEXT NOT NULL DEFAULT 'default',
    role         TEXT NOT NULL,
    content      TEXT NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now():
    """Current local time with UTC offset."""
    return datetime.datetime.now().astimezone().replace(microsecond=0)


def now_iso():
    return now().isoformat()


def connect():
    global _conn
    with _lock:
        if _conn is None:
            settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(SCHEMA)
            _conn.commit()
    return _conn


def query(sql, params=()):
    with _lock:
        return [dict(row) for row in connect().execute(sql, params).fetchall()]


def insert(sql, params=()):
    """Run an INSERT and return the new row's id."""
    with _lock:
        cursor = connect().execute(sql, params)
        connect().commit()
        return cursor.lastrowid


def execute(sql, params=()):
    """Run an UPDATE/DELETE and return how many rows changed."""
    with _lock:
        cursor = connect().execute(sql, params)
        connect().commit()
        return cursor.rowcount


# --- Reminders ---------------------------------------------------------------

def add_reminder(text, due_at, repeat="none"):
    rid = insert(
        "INSERT INTO reminders (text, due_at, repeat, created_at) VALUES (?, ?, ?, ?)",
        (text, due_at, repeat, now_iso()),
    )
    return get_reminder(rid)


def get_reminder(rid):
    rows = query("SELECT * FROM reminders WHERE id = ?", (rid,))
    return rows[0] if rows else None


def pending_reminders():
    rows = query("SELECT * FROM reminders WHERE status = 'pending'")
    return sorted(rows, key=lambda r: datetime.datetime.fromisoformat(r["due_at"]))


def cancel_reminder(rid):
    return execute(
        "UPDATE reminders SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (rid,)
    )


def mark_reminder_fired(rid, next_due=None):
    if next_due:
        execute("UPDATE reminders SET due_at = ?, last_fired_at = ? WHERE id = ?",
                (next_due, now_iso(), rid))
    else:
        execute("UPDATE reminders SET status = 'done', last_fired_at = ? WHERE id = ?",
                (now_iso(), rid))


# --- Tasks -------------------------------------------------------------------

def add_task(title, notes=None, due_date=None):
    tid = insert(
        "INSERT INTO tasks (title, notes, due_date, created_at) VALUES (?, ?, ?, ?)",
        (title, notes, due_date, now_iso()),
    )
    return get_task(tid)


def get_task(tid):
    rows = query("SELECT * FROM tasks WHERE id = ?", (tid,))
    return rows[0] if rows else None


def list_tasks(include_done=False):
    sql = "SELECT * FROM tasks" + ("" if include_done else " WHERE done = 0")
    return query(sql + " ORDER BY done, due_date IS NULL, due_date, id")


def complete_task(tid):
    return execute("UPDATE tasks SET done = 1, done_at = ? WHERE id = ? AND done = 0",
                   (now_iso(), tid))


def delete_task(tid):
    return execute("DELETE FROM tasks WHERE id = ?", (tid,))


# --- Memories ----------------------------------------------------------------

def add_memory(content, category="fact"):
    mid = insert("INSERT INTO memories (content, category, created_at) VALUES (?, ?, ?)",
                  (content, category, now_iso()))
    return query("SELECT * FROM memories WHERE id = ?", (mid,))[0]


def delete_memory(mid):
    return execute("DELETE FROM memories WHERE id = ?", (mid,))


def list_memories():
    return query("SELECT * FROM memories ORDER BY id")


def relevant_memories(text, limit=30):
    """Simple keyword match plus the most recent memories. (Embeddings come later.)"""
    words = {w.strip(".,!?'\"").lower() for w in text.split() if len(w) > 3}
    rows = list_memories()
    scored = []
    for row in rows:
        content = row["content"].lower()
        score = sum(1 for w in words if w in content)
        scored.append((score, row["id"], row))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [row for _, _, row in scored[:limit]]


# --- Conversation history ----------------------------------------------------

def add_message(role, content, conversation="default"):
    insert("INSERT INTO messages (conversation, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation, role, content, now_iso()))


def recent_messages(conversation="default", limit=12):
    rows = query(
        "SELECT role, content FROM messages WHERE conversation = ? ORDER BY id DESC LIMIT ?",
        (conversation, limit),
    )
    return list(reversed(rows))


def clear_conversation(conversation="default"):
    return execute("DELETE FROM messages WHERE conversation = ?", (conversation,))


# --- Notifications (for the Pi and web app to pick up) -----------------------

def add_notification(kind, text):
    return insert("INSERT INTO notifications (kind, text, created_at) VALUES (?, ?, ?)",
                   (kind, text, now_iso()))


def notifications_after(after_id=0):
    return query("SELECT * FROM notifications WHERE id > ? ORDER BY id", (after_id,))


# --- Small key/value store (e.g. when the digest was last sent) --------------

def get_value(key, default=None):
    rows = query("SELECT value FROM kv WHERE key = ?", (key,))
    return rows[0]["value"] if rows else default


def set_value(key, value):
    execute("INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
