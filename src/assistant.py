"""
Luna's main loop: listen for the wake word, then handle the command.

Commands are matched directly here (fast and reliable). Later, anything not
matched will be passed to the AI model on the Luna Core server.
"""

import datetime
import re
import threading
import time

import config
import scheduler
import timeparse
from commands import (
    alarm,
    get_weather,
    is_ringing,
    mute,
    next_track,
    pause,
    play,
    play_search,
    previous_track,
    turn_off_alarm,
    volume_down,
    volume_up,
)
from speech import listen
from tts import speak


WAKE_PATTERN = re.compile(r"\b(" + "|".join(map(re.escape, config.WAKE_WORDS)) + r")\b")
STOP_WORDS = ("stop", "off", "okay", "ok", "enough", "awake", "shut up")

morning_weather = None


# --- Alarms ------------------------------------------------------------------

def on_alarm(entry):
    """Called by the scheduler when an alarm or timer is due."""
    global morning_weather

    if entry["label"] == "timer":
        alarm()
        return

    alarm()
    # Fetch the weather while the alarm rings, ready for "Good morning".
    try:
        morning_weather = get_weather()
    except Exception as error:
        print(f"[weather] {error}")
        morning_weather = None


def stop_alarm_response():
    global morning_weather

    turn_off_alarm()
    hour = datetime.datetime.now().hour
    greeting = "Good morning" if hour < 12 else "Okay"
    response = f"{greeting} {config.USER_NAME}."
    if morning_weather and hour < 12:
        response += " " + morning_weather
    morning_weather = None
    return response


def set_alarm(command):
    repeat = "daily" if any(w in command for w in ("every day", "everyday", "daily", "every morning")) else "once"
    parsed = timeparse.parse_clock_time(command)
    if parsed is None:
        return "What time should I set the alarm for?"

    when = timeparse.next_occurrence(*parsed)
    scheduler.add_alarm(when, repeat=repeat)
    if repeat == "daily":
        return f"Daily alarm set, starting {timeparse.describe(when)}."
    return f"Alarm set for {timeparse.describe(when)}."


def set_timer(command):
    duration = timeparse.parse_duration(command)
    if duration is None:
        return "How long should the timer be?"
    scheduler.add_alarm(datetime.datetime.now() + duration, label="timer")

    minutes, seconds = divmod(int(duration.total_seconds()), 60)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if seconds:
        parts.append(f"{seconds} second{'s' if seconds != 1 else ''}")
    return f"Timer set for {' and '.join(parts)}."


def describe_alarms():
    upcoming = scheduler.next_alarm()
    if upcoming is None:
        return "You don't have any alarms set."
    when = datetime.datetime.fromisoformat(upcoming["next"])
    count = len(scheduler.list_alarms("alarm"))
    extra = f" You have {count} alarms in total." if count > 1 else ""
    daily = " It repeats every day." if upcoming["repeat"] == "daily" else ""
    return f"Your next alarm is {timeparse.describe(when)}.{daily}{extra}"


# --- Command handling --------------------------------------------------------

def handle_command(command):
    command = command.lower().strip()

    # Alarm ringing: almost anything turns it off.
    if is_ringing() and (any(w in command for w in STOP_WORDS) or "alarm" in command):
        return stop_alarm_response()

    if "timer" in command or re.search(r"\bin (a|an|\w+) (minute|hour|second)", command):
        if "cancel" in command or "stop" in command:
            removed = scheduler.cancel_all("timer")
            return "Timer cancelled." if removed else "There's no timer running."
        return set_timer(command)

    if "alarm" in command or "wake me" in command:
        if any(w in command for w in ("cancel", "delete", "remove", "clear")):
            removed = scheduler.cancel_all("alarm")
            return f"Cancelled {removed} alarm{'s' if removed != 1 else ''}." if removed else "There were no alarms to cancel."
        if any(w in command for w in ("what", "when", "list", "any", "next")):
            return describe_alarms()
        if "turn off" in command or "stop" in command:
            return stop_alarm_response() if is_ringing() else "No alarm is ringing."
        return set_alarm(command)

    if "time" in command and ("what" in command or "tell" in command):
        now = datetime.datetime.now()
        return f"It's {now.hour % 12 or 12}:{now.minute:02d}."

    if "weather" in command:
        return get_weather()

    # Music
    if command.startswith("play "):
        return play_search(command.removeprefix("play ").strip())
    if command in ("play", "resume", "play music", "resume music"):
        return play()
    if "pause" in command or command == "stop":
        pause()
        return None
    if "next" in command or "skip" in command:
        next_track()
        return None
    if "previous" in command or "go back" in command:
        previous_track()
        return None

    # Volume
    if "volume up" in command or "turn it up" in command or "louder" in command:
        volume_up()
        return None
    if "volume down" in command or "turn it down" in command or "quieter" in command:
        volume_down()
        return None
    if "mute" in command:
        mute()
        return None

    if "hello" in command or command in ("hi", "hey"):
        return f"Hello {config.USER_NAME}."
    if "who are you" in command:
        return "I'm Luna, your personal assistant."
    if command in ("thanks", "thank you", "never mind", "nevermind", "cancel"):
        return None

    return "I don't know how to do that yet."


def _split_wake_word(heard):
    match = WAKE_PATTERN.search(heard)
    if not match:
        return None
    return heard[match.end():].strip()


# --- Main loop ---------------------------------------------------------------

def start_luna():
    scheduler.start(on_alarm=on_alarm)
    if config.DAILY_ALARM:
        scheduler.ensure_daily(config.DAILY_ALARM)

    print("Luna is running. Say 'Luna' to wake me.")

    while True:
        try:
            heard = listen().lower().strip()

            # While the alarm rings, no wake word needed.
            if is_ringing() and any(w in heard for w in STOP_WORDS + ("luna",)):
                speak(stop_alarm_response())
                continue

            command = _split_wake_word(heard)
            if command is None:
                continue

            if not command:
                speak("Yes?")
                command = listen(timeout=8).lower().strip()
                if not command:
                    continue

            response = handle_command(command)
            if response:
                speak(response)

        except KeyboardInterrupt:
            print("\nGoodbye.")
            break
        except Exception as error:
            # Never let one bad command kill the assistant.
            print(f"[luna] Error: {error!r}")
            try:
                speak("Sorry, something went wrong.")
            except Exception:
                pass
            time.sleep(1)
