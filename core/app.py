"""
Trapper - HTTP API for Luna (the always-on server).

    GET  /                     chat page (phone/PC)
    GET  /health               model status
    POST /chat                 {"message": "...", "mode": "auto|fast|heavy"}
    GET  /reminders            POST /reminders     DELETE /reminders/{id}
    GET  /tasks                POST /tasks         POST /tasks/{id}/done   DELETE /tasks/{id}
    GET  /memories             DELETE /memories/{id}
    GET  /notifications?after=ID     (the Pi polls this to speak reminders)
    GET  /digest/preview?ai=1  view today's morning digest in the browser
    POST /digest/send          build and email it now
    GET  /workouts?days=7      Hevy summary
    POST /conversation/clear

If LUNA_CORE_TOKEN is set, send it as "Authorization: Bearer <token>".
"""

from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core import agent, db, digest, hevy, notifier, settings, tools
from core.llm import router


app = FastAPI(title=f"{settings.SERVER_NAME} - {settings.ASSISTANT_NAME} server")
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
    print(f"[{settings.SERVER_NAME}] Database: {settings.DB_PATH}")
    ready, missing = digest.email_ready()
    if settings.DIGEST_ENABLED:
        print(f"[{settings.SERVER_NAME}] Morning digest: "
              + (f"{settings.DIGEST_TIME} to {settings.DIGEST_TO}" if ready else f"off - missing {', '.join(missing)}"))
    print(f"[{settings.SERVER_NAME}] Hevy: {'connected' if settings.HEVY_API_KEY else 'no HEVY_API_KEY'}")
    if settings.HOST != "127.0.0.1" and not settings.TOKEN:
        print(f"[{settings.SERVER_NAME}] WARNING: listening on the network without LUNA_CORE_TOKEN set.")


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


# --- Digest & Hevy -----------------------------------------------------------

@app.get("/digest/preview", dependencies=[Depends(require_token)], response_class=HTMLResponse)
def digest_preview(ai: bool = True):
    personal = digest.gather_personal()
    news, errors = digest.gather_news()
    overview = digest.ai_overview(personal, news) if ai else None
    _, body, _ = digest.render(personal, news, overview)
    if errors:
        body = body.replace("</body>", "<pre style='color:#c0392b;padding:16px'>Feeds that failed:\n"
                            + "\n".join(errors) + "</pre></body>")
    return body


@app.post("/digest/send", dependencies=[Depends(require_token)])
def digest_send():
    try:
        result = digest.send_now()
    except Exception as error:
        raise HTTPException(400, str(error))
    return {"ok": True, "to": settings.DIGEST_TO, "subject": result["subject"],
            "used_ai": result["used_ai"], "feed_errors": result["feed_errors"]}


@app.get("/workouts", dependencies=[Depends(require_token)])
def workouts(days: int = 7):
    try:
        return hevy.weekly_summary(days)
    except hevy.HevyError as error:
        raise HTTPException(400, str(error))
