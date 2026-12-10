"""
Hevy workout tracker (https://api.hevyapp.com/docs). Needs Hevy Pro.
The API key goes in .env as HEVY_API_KEY and is sent in the "api-key" header.
"""

import datetime

import requests

from core import settings


BASE_URL = "https://api.hevyapp.com/v1"
PAGE_SIZE = 10  # Hevy's maximum for /workouts


class HevyError(Exception):
    pass


def _get(path, **params):
    if not settings.HEVY_API_KEY:
        raise HevyError("No HEVY_API_KEY in .env")
    try:
        resp = requests.get(f"{BASE_URL}{path}", params=params, timeout=15,
                            headers={"api-key": settings.HEVY_API_KEY, "accept": "application/json"})
    except requests.RequestException as error:
        raise HevyError(f"Couldn't reach Hevy: {error}") from error
    if resp.status_code == 401:
        raise HevyError("Hevy rejected the API key (it needs Hevy Pro and a key from hevy.com/settings?developer)")
    if resp.status_code >= 400:
        raise HevyError(f"Hevy returned {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _parse_time(value):
    if not value:
        return None
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()


def workout_count():
    return _get("/workouts/count").get("workout_count")


def recent_workouts(limit=5):
    """Newest first."""
    return _get("/workouts", page=1, pageSize=min(limit, PAGE_SIZE)).get("workouts", [])[:limit]


def workouts_since(days=7, max_pages=10):
    cutoff = datetime.datetime.now().astimezone() - datetime.timedelta(days=days)
    found = []
    for page in range(1, max_pages + 1):
        data = _get("/workouts", page=page, pageSize=PAGE_SIZE)
        workouts = data.get("workouts", [])
        for workout in workouts:
            start = _parse_time(workout.get("start_time"))
            if start and start < cutoff:
                return found
            found.append(workout)
        if page >= data.get("page_count", page) or not workouts:
            break
    return found


def summarize(workout):
    """A compact summary of one workout for the AI model and the digest."""
    start = _parse_time(workout.get("start_time"))
    end = _parse_time(workout.get("end_time"))
    exercises = workout.get("exercises", []) or []

    sets = 0
    volume = 0.0
    names = []
    for exercise in exercises:
        names.append(exercise.get("title", "?"))
        for s in exercise.get("sets", []) or []:
            if s.get("type") == "warmup":
                continue
            sets += 1
            if s.get("weight_kg") and s.get("reps"):
                volume += s["weight_kg"] * s["reps"]

    return {
        "title": workout.get("title") or "Workout",
        "date": start.strftime("%a %d %b") if start else None,
        "start": start.isoformat() if start else None,
        "minutes": round((end - start).total_seconds() / 60) if start and end else None,
        "exercises": names,
        "working_sets": sets,
        "volume_kg": round(volume),
    }


def weekly_summary(days=7):
    """Workouts in the last `days` days, summarised."""
    workouts = [summarize(w) for w in workouts_since(days)]
    return {
        "days": days,
        "count": len(workouts),
        "total_minutes": sum(w["minutes"] or 0 for w in workouts),
        "total_volume_kg": sum(w["volume_kg"] for w in workouts),
        "workouts": workouts,
    }
