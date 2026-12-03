"""
Turn spoken times into datetimes.

Vosk writes numbers as words ("seven thirty"), Whisper writes digits
("7:30 a.m."), so both are handled.

    parse_clock_time("set an alarm for six forty five am")  -> (6, 45, "am")
    parse_duration("set a timer for twenty minutes")        -> timedelta(minutes=20)
    next_occurrence(7, 30, None, now)                       -> next 7:30 (AM or PM)
"""

import datetime
import re


UNITS = {
    "zero": 0, "oh": 0, "o": 0,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
    "a": 1, "an": 1,
}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}

AM_WORDS = {"am", "morning"}
PM_WORDS = {"pm", "afternoon", "evening", "night", "tonight"}


def _tokens(text):
    text = text.lower()
    text = re.sub(r"\ba\.?\s?m\b\.?", " am ", text)
    text = re.sub(r"\bp\.?\s?m\b\.?", " pm ", text)
    text = text.replace("o'clock", " oclock ").replace("o clock", " oclock ")
    text = re.sub(r"(\d)[:.](\d\d)", r"\1 : \2", text)
    text = re.sub(r"(\d)(am|pm)\b", r"\1 \2", text)
    text = re.sub(r"[^a-z0-9: ]", " ", text)
    return text.split()


def _number_at(tokens, i, allow_article=False):
    """Read a number (digits or words, up to 59) at tokens[i]. Returns (value, next_i)."""
    if i >= len(tokens):
        return None, i

    token = tokens[i]

    if token.isdigit():
        return int(token), i + 1

    if token in TENS:
        value = TENS[token]
        if i + 1 < len(tokens) and tokens[i + 1] in UNITS and 1 <= UNITS[tokens[i + 1]] <= 9 \
                and tokens[i + 1] not in ("a", "an", "o", "oh"):
            return value + UNITS[tokens[i + 1]], i + 2
        return value, i + 1

    if token in UNITS:
        if token in ("a", "an") and not allow_article:
            return None, i
        if token in ("o", "oh", "zero"):
            return None, i
        return UNITS[token], i + 1

    return None, i


def _meridiem_after(tokens, i):
    for token in tokens[i:i + 4]:
        if token in AM_WORDS:
            return "am"
        if token in PM_WORDS:
            return "pm"
    return None


def parse_clock_time(text):
    """Return (hour, minute, meridiem or None), or None if no time is found."""
    tokens = _tokens(text)

    for i, token in enumerate(tokens):
        # "half past seven", "quarter past six", "quarter to eight"
        if token in ("half", "quarter") and i + 2 < len(tokens) and tokens[i + 1] in ("past", "to"):
            hour, j = _number_at(tokens, i + 2)
            if hour is None:
                continue
            offset = 30 if token == "half" else 15
            if tokens[i + 1] == "past":
                return hour, offset, _meridiem_after(tokens, j)
            return (hour - 1) % 24 or 12, 60 - offset, _meridiem_after(tokens, j)

        hour, j = _number_at(tokens, i)
        if hour is None or hour > 23:
            continue

        # Ignore durations such as "in ten minutes"
        if j < len(tokens) and tokens[j].startswith(("minute", "hour", "second")):
            continue

        minute = 0
        if j < len(tokens) and tokens[j] == ":":
            j += 1
        if j < len(tokens) and tokens[j] in ("oh", "o", "zero"):
            value, k = _number_at(tokens, j + 1)
            if value is not None and value < 10:
                minute, j = value, k
        elif j < len(tokens) and tokens[j] == "oclock":
            j += 1
        else:
            value, k = _number_at(tokens, j)
            if value is not None and value < 60:
                minute, j = value, k

        return hour, minute, _meridiem_after(tokens, j)

    return None


def parse_duration(text):
    """'twenty five minutes', 'an hour', 'half an hour', '90 seconds' -> timedelta."""
    tokens = _tokens(text)

    if "half" in tokens and any(t.startswith("hour") for t in tokens):
        idx = tokens.index("half")
        if idx + 2 < len(tokens) and tokens[idx + 1] in ("a", "an") and tokens[idx + 2].startswith("hour"):
            return datetime.timedelta(minutes=30)

    total = datetime.timedelta()
    found = False

    for i, token in enumerate(tokens):
        unit = None
        if token.startswith("hour"):
            unit = "hours"
        elif token.startswith("minute"):
            unit = "minutes"
        elif token.startswith("second"):
            unit = "seconds"
        if unit is None:
            continue

        # Look back for the number that belongs to this unit.
        for start in (i - 2, i - 1):
            if start < 0:
                continue
            value, end = _number_at(tokens, start, allow_article=True)
            if value is not None and end == i:
                total += datetime.timedelta(**{unit: value})
                found = True
                break

    return total if found and total.total_seconds() > 0 else None


def _to_24h(hour, meridiem):
    if meridiem == "am":
        return 0 if hour == 12 else hour
    if meridiem == "pm":
        return hour if hour == 12 else hour + 12
    return hour


def next_occurrence(hour, minute, meridiem=None, now=None):
    """The next datetime matching the time. Without AM/PM, picks whichever comes first."""
    now = now or datetime.datetime.now()

    if meridiem or hour == 0 or hour > 12:
        candidates = [_to_24h(hour, meridiem)]
    else:
        candidates = [hour % 12, hour % 12 + 12]

    best = None
    for h in candidates:
        when = now.replace(hour=h, minute=minute, second=0, microsecond=0)
        if when <= now:
            when += datetime.timedelta(days=1)
        if best is None or when < best:
            best = when
    return best


def describe(when, now=None):
    """Human-friendly time for Luna to say, e.g. '7:30 in the morning tomorrow'."""
    now = now or datetime.datetime.now()

    hour12 = when.hour % 12 or 12
    clock = f"{hour12} o'clock" if when.minute == 0 else f"{hour12}:{when.minute:02d}"

    if when.hour < 12:
        part = "in the morning"
    elif when.hour < 17:
        part = "in the afternoon"
    else:
        part = "in the evening"

    days = (when.date() - now.date()).days
    if days == 0:
        day = "today"
    elif days == 1:
        day = "tomorrow"
    else:
        day = "on " + when.strftime("%A")

    if when.hour == 0 and when.minute == 0:
        return f"midnight {day}"
    if when.hour == 12 and when.minute == 0:
        return f"midday {day}"
    return f"{clock} {part} {day}"
