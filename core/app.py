"""
Luna Core HTTP API.

    GET  /                     chat page (phone/PC)
    GET  /health               model status
    POST /chat                 {"message": "...", "mode": "auto|fast|heavy"}
    GET  /reminders            POST /reminders     DELETE /reminders/{id}
    GET  /tasks                POST /tasks         POST /tasks/{id}/done   DELETE /tasks/{id}
    GET  /memories             DELETE /memories/{id}
    GET  /notifications?after=ID     (the Pi polls this to speak reminders)
    POST /conversation/clear

If LUNA_CORE_TOKEN is set, send it as "Authorization: Bearer <token>".
"""

from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core import agent, db, notifier, settings, tools
from core.llm import router


app = FastAPI(title="Luna Core")
STATIC = Path(__file__).parent / "static"


def require_token(authorization: Optional[str] = Header(default=None),
                  token: Optional[str] = Query(default=None)):
    if not settings.TOKEN:
        return
    supplied = token or (authorization or "").removeprefix("Bearer ").strip()
    if supplied != settings.TOKEN:
        raise HTTPException(status_code=401, detail="Missing or wrong Luna token")


@app.on_event("startup")
def startup():
    db.connect()
    notifier.start()
    print(f"[core] Database: {settings.DB_PATH}")
    if settings.HOST != "127.0.0.1" and not settings.TOKEN:
        print("[core] WARNING: listening on the network without LUNA_CORE_TOKEN set.")


# --- Pages -------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"ok": True, "time": db.now_iso(), "models": router.status()}


# --- Chat --------------------------------------------------------------------

class ChatIn(BaseModel):
    message: str
    mode: str = "auto"
    conversation: str = "default"


@app.post("/chat", dependencies=[Depends(require_token)])
def chat(body: ChatIn):
    if not body.message.strip():
        raise HTTPException(400, "Empty message")
    return agent.chat(body.message.strip(), body.mode, body.conversation)


@app.post("/conversation/clear", dependencies=[Depends(require_token)])
def clear_conversation(conversation: str = "default"):
    return {"deleted": db.clear_conversation(conversation)}


# --- Reminders ---------------------------------------------------------------

class ReminderIn(BaseModel):
    text: str
    due_at: str
    repeat: str = "none"


@app.get("/reminders", dependencies=[Depends(require_token)])
def get_reminders():
    return tools.list_reminders()["reminders"]


@app.post("/reminders", dependencies=[Depends(require_token)])
def post_reminder(body: ReminderIn):
    result = tools.add_reminder(body.text, body.due_at, body.repeat)
    if not result["ok"]:
        raise HTTPException(400, result["error"])
    return result["reminder"]


@app.delete("/reminders/{rid}", dependencies=[Depends(require_token)])
def delete_reminder(rid: int):
    return tools.cancel_reminder(rid)


# --- Tasks -------------------------------------------------------------------

class TaskIn(BaseModel):
    title: str
    notes: Optional[str] = None
    due_date: Optional[str] = None


@app.get("/tasks", dependencies=[Depends(require_token)])
def get_tasks(include_done: bool = False):
    return db.list_tasks(include_done)


@app.post("/tasks", dependencies=[Depends(require_token)])
def post_task(body: TaskIn):
    result = tools.add_task(body.title, body.notes, body.due_date)
    if not result["ok"]:
        raise HTTPException(400, result["error"])
    return result["task"]


@app.post("/tasks/{tid}/done", dependencies=[Depends(require_token)])
def done_task(tid: int):
    return tools.complete_task(tid)


@app.delete("/tasks/{tid}", dependencies=[Depends(require_token)])
def delete_task(tid: int):
    return {"ok": bool(db.delete_task(tid))}


# --- Memories & notifications ------------------------------------------------

@app.get("/memories", dependencies=[Depends(require_token)])
def get_memories():
    return db.list_memories()


@app.delete("/memories/{mid}", dependencies=[Depends(require_token)])
def delete_memory(mid: int):
    return tools.forget(mid)


@app.get("/notifications", dependencies=[Depends(require_token)])
def get_notifications(after: int = 0):
    return db.notifications_after(after)
