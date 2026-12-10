"""
Morning email digest: weather, today's reminders, tasks, Hevy workouts, and
headlines (world, NZ, rugby, basketball, NZ sport, AI) with an optional short
AI-written overview.

Feeds are configured in config/digest.json. Email is sent over SMTP (.env).

    build()            -> {"subject", "html", "text", "sections", ...}
    send_now()         -> builds and emails it
    maybe_send(now)    -> called by the notifier every few seconds; sends once a day
"""

import datetime
import email.utils
import html
import json
import re
import smtplib
import ssl
import threading
import xml.etree.ElementTree as ET
from email.message import EmailMessage

import requests

from core import db, hevy, settings, tools
from core.llm import LLMError, router, strip_think


USER_AGENT = "Mozilla/5.0 (Trapper personal news digest)"
_send_lock = threading.Lock()


# --- Feeds -------------------------------------------------------------------

def _text(element, *names):
    for name in names:
        found = element.find(name)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def _strip_ns(tree):
    for el in tree.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return tree


def _parse_date(value):
    if not value:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone()


def fetch_feed(url):
    """Return [{title, link, published, source}] from an RSS or Atom feed."""
    resp = requests.get(url, timeout=15, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    root = _strip_ns(ET.fromstring(resp.content))

    source = _text(root.find("channel") if root.find("channel") is not None else root, "title")
    items = []

    for item in root.iter("item"):  # RSS
        items.append({
            "title": html.unescape(_text(item, "title")),
            "link": _text(item, "link", "guid"),
            "published": _parse_date(_text(item, "pubDate", "date")),
            "source": _text(item, "source") or source,
        })
    for entry in root.iter("entry"):  # Atom
        link = entry.find("link")
        items.append({
            "title": html.unescape(_text(entry, "title")),
            "link": link.get("href", "") if link is not None else "",
            "published": _parse_date(_text(entry, "published", "updated")),
            "source": source,
        })
    return [i for i in items if i["title"]]


def _normalise_title(title):
    title = re.sub(r"\s+-\s+[^-]{2,40}$", "", title)  # Google News appends " - Publisher"
    return re.sub(r"[^a-z0-9 ]", "", title.lower()).strip()


def _matches(title, keywords):
    if not keywords:
        return True
    lowered = title.lower()
    return any(re.search(r"\b" + re.escape(k.lower()) + r"\b", lowered) for k in keywords)


def load_config():
    with open(settings.DIGEST_FEEDS_FILE, encoding="utf-8") as f:
        return json.load(f)


def gather_news(config=None):
    config = config or load_config()
    cutoff = db.now() - datetime.timedelta(hours=config.get("hours", 30))
    seen = set()
    cache = {}
    sections = []
    errors = []

    for section in config["sections"]:
        candidates = []
        for url in section.get("feeds", []):
            if url not in cache:
                try:
                    cache[url] = fetch_feed(url)
                except Exception as error:
                    cache[url] = []
                    errors.append(f"{url}: {error}")
            candidates += cache[url]

        candidates.sort(key=lambda i: i["published"] or cutoff, reverse=True)
        chosen = []
        for item in candidates:
            key = _normalise_title(item["title"])
            if key in seen:
                continue
            if item["published"] and item["published"] < cutoff:
                continue
            if not _matches(item["title"], section.get("keywords")):
                continue
            seen.add(key)
            chosen.append(item)
            if len(chosen) >= section.get("max", 5):
                break

        sections.append({"title": section["title"], "items": chosen})

    return sections, errors


# --- Personal section --------------------------------------------------------

def gather_personal():
    now = db.now()
    end_of_day = now.replace(hour=23, minute=59, second=59)

    weather = tools.get_weather()
    reminders = [
        r for r in db.pending_reminders()
        if datetime.datetime.fromisoformat(r["due_at"]) <= end_of_day
    ]
    tasks = db.list_tasks()
    today = now.date().isoformat()
    for task in tasks:
        task["overdue"] = bool(task["due_date"] and task["due_date"] < today)
        task["due_today"] = task["due_date"] == today

    workouts = None
    if settings.HEVY_API_KEY:
        try:
            workouts = hevy.weekly_summary(7)
        except hevy.HevyError as error:
            workouts = {"error": str(error)}

    return {"weather": weather, "reminders": reminders, "tasks": tasks, "workouts": workouts}


# --- AI overview -------------------------------------------------------------

def ai_overview(personal, news):
    if not settings.DIGEST_USE_AI:
        return None
    provider, _ = router.pick("auto")
    if not provider.is_up():
        return None

    headlines = "\n".join(
        f"[{s['title']}] {i['title']}" for s in news for i in s["items"]
    )
    weather = personal["weather"]
    facts = {
        "weather": weather if weather.get("ok") else None,
        "reminders_today": [r["text"] for r in personal["reminders"]],
        "open_tasks": [t["title"] for t in personal["tasks"][:8]],
        "workouts_last_7_days": (personal["workouts"] or {}).get("count"),
    }
    prompt = (
        f"Write a warm, brief good-morning note for {settings.USER_NAME} (4-6 sentences, plain text, no lists, "
        f"no markdown). Mention the weather and anything on today's plate, then the 2-3 most important or "
        f"interesting headlines. Only use the information given - don't invent details.\n\n"
        f"Personal: {json.dumps(facts, default=str)}\n\nHeadlines:\n{headlines}"
    )
    try:
        reply = provider.chat([{"role": "user", "content": prompt}], max_tokens=400, temperature=0.5)
        return strip_think(reply.get("content")) or None
    except LLMError as error:
        print(f"[digest] AI overview skipped: {error}")
        return None


# --- Rendering ---------------------------------------------------------------

def _ago(published, now):
    if not published:
        return ""
    hours = int((now - published).total_seconds() // 3600)
    return "just now" if hours < 1 else f"{hours}h ago"


def _friendly_time(iso):
    when = datetime.datetime.fromisoformat(iso)
    return when.strftime("%I:%M %p").lstrip("0")


def render(personal, news, overview, now=None):
    now = now or db.now()
    e = html.escape
    date_line = now.strftime("%A %d %B").replace(" 0", " ")
    subject = f"Good morning {settings.USER_NAME} - {date_line}"

    text = [subject, ""]
    parts = []

    def h2(title):
        parts.append(f'<h2 style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;'
                     f'color:#6b6f80;margin:28px 0 10px;border-bottom:1px solid #e6e7ec;padding-bottom:6px">{e(title)}</h2>')
        text.extend(["", title.upper()])

    if overview:
        parts.append(f'<p style="font-size:16px;line-height:1.6;margin:0 0 8px">{e(overview)}</p>')
        text.append(overview)

    # Today
    h2("Today")
    rows = []
    weather = personal["weather"]
    if weather.get("ok"):
        w = (f"{weather['temp_c']}°C and {weather['description']} in {weather['location']}, "
             f"high {weather['high_c']}°, low {weather['low_c']}°")
        rows.append(("Weather", w))
    if personal["reminders"]:
        for r in personal["reminders"]:
            rows.append((_friendly_time(r["due_at"]), r["text"]))
    else:
        rows.append(("Reminders", "Nothing scheduled today"))
    for label, value in rows:
        parts.append(f'<p style="margin:4px 0;font-size:15px"><b style="display:inline-block;min-width:90px">'
                     f'{e(label)}</b>{e(value)}</p>')
        text.append(f"{label}: {value}")

    # Tasks
    if personal["tasks"]:
        h2("To do")
        for task in personal["tasks"][:12]:
            flag = " (overdue)" if task["overdue"] else " (due today)" if task["due_today"] else ""
            colour = "#c0392b" if task["overdue"] else "#1f2330"
            parts.append(f'<p style="margin:4px 0;font-size:15px;color:{colour}">☐ {e(task["title"])}{e(flag)}</p>')
            text.append(f"- {task['title']}{flag}")

    # Gym
    workouts = personal["workouts"]
    if workouts:
        h2("Gym (last 7 days)")
        if "error" in workouts:
            line = f"Couldn't load Hevy: {workouts['error']}"
            parts.append(f'<p style="font-size:14px;color:#6b6f80">{e(line)}</p>')
            text.append(line)
        else:
            line = (f"{workouts['count']} workout{'s' if workouts['count'] != 1 else ''}, "
                    f"{workouts['total_minutes']} min, {workouts['total_volume_kg']:,} kg lifted")
            parts.append(f'<p style="margin:4px 0;font-size:15px">{e(line)}</p>')
            text.append(line)
            for w in workouts["workouts"][:5]:
                detail = f"{w['date']}: {w['title']} - {w['working_sets']} sets"
                if w["minutes"]:
                    detail += f", {w['minutes']} min"
                parts.append(f'<p style="margin:2px 0 2px 12px;font-size:14px;color:#4a4f60">{e(detail)}</p>')
                text.append(f"  {detail}")

    # News
    for section in news:
        if not section["items"]:
            continue
        h2(section["title"])
        for item in section["items"]:
            meta = " · ".join(x for x in (item.get("source"), _ago(item["published"], now)) if x)
            parts.append(
                f'<p style="margin:0 0 10px;font-size:15px;line-height:1.4">'
                f'<a href="{e(item["link"])}" style="color:#1f2330;text-decoration:none;font-weight:600">{e(item["title"])}</a>'
                f'<br><span style="font-size:12px;color:#8b90a0">{e(meta)}</span></p>')
            text.append(f"- {item['title']} ({item['link']})")

    footer = f"Sent by {settings.ASSISTANT_NAME} from {settings.SERVER_NAME}. Edit sections in config/digest.json."
    body = (
        '<!DOCTYPE html><html><body style="margin:0;background:#f4f5f8;'
        'font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#1f2330">'
        '<div style="max-width:620px;margin:0 auto;padding:24px 16px">'
        '<div style="background:#ffffff;border-radius:14px;padding:24px 22px">'
        f'<p style="margin:0;font-size:13px;color:#8b90a0">{e(date_line)}</p>'
        f'<h1 style="margin:4px 0 16px;font-size:24px">Good morning, {e(settings.USER_NAME)}</h1>'
        + "".join(parts) +
        '</div>'
        f'<p style="font-size:12px;color:#8b90a0;text-align:center;margin-top:14px">{e(footer)}</p>'
        '</div></body></html>'
    )
    text += ["", footer]
    return subject, body, "\n".join(text)


def build():
    personal = gather_personal()
    news, errors = gather_news()
    overview = ai_overview(personal, news)
    subject, body, text = render(personal, news, overview)
    if errors:
        print("[digest] Some feeds failed:\n  " + "\n  ".join(errors))
    return {"subject": subject, "html": body, "text": text, "feed_errors": errors,
            "used_ai": overview is not None}


# --- Sending -----------------------------------------------------------------

def email_ready():
    missing = [name for name in ("SMTP_USER", "SMTP_PASSWORD", "DIGEST_TO")
               if not getattr(settings, name)]
    return (not missing), missing


def send_email(subject, html_body, text_body):
    ready, missing = email_ready()
    if not ready:
        raise RuntimeError(f"Email not set up - add {', '.join(missing)} to .env")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = email.utils.formataddr((settings.ASSISTANT_NAME, settings.DIGEST_FROM))
    message["To"] = settings.DIGEST_TO
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=context, timeout=30) as smtp:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as smtp:
            smtp.starttls(context=context)
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)


def send_now():
    digest = build()
    send_email(digest["subject"], digest["html"], digest["text"])
    db.set_value("digest_last_sent", db.now().date().isoformat())
    print(f"[digest] Sent to {settings.DIGEST_TO}")
    return digest


def _hhmm(value):
    hour, minute = (int(x) for x in value.split(":"))
    return hour, minute


def maybe_send(now=None):
    """Send today's digest once, between DIGEST_TIME and DIGEST_CATCHUP_UNTIL."""
    if not settings.DIGEST_ENABLED or not email_ready()[0]:
        return False
    now = now or db.now()
    start = now.replace(hour=_hhmm(settings.DIGEST_TIME)[0], minute=_hhmm(settings.DIGEST_TIME)[1],
                        second=0, microsecond=0)
    until = now.replace(hour=_hhmm(settings.DIGEST_CATCHUP_UNTIL)[0],
                        minute=_hhmm(settings.DIGEST_CATCHUP_UNTIL)[1], second=0, microsecond=0)
    today = now.date().isoformat()

    if not (start <= now <= until) or db.get_value("digest_attempted") == today:
        return False
    if not _send_lock.acquire(blocking=False):
        return False
    try:
        db.set_value("digest_attempted", today)  # one attempt per day, even if it fails
        send_now()
        return True
    except Exception as error:
        print(f"[digest] Failed: {error}")
        db.add_notification("digest", f"Morning digest failed: {error}")
        return False
    finally:
        _send_lock.release()
