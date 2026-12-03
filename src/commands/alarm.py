"""
Alarm sound playback. The sound loops until turned off, or stops by itself
after LUNA_ALARM_MAX_MINUTES so it never rings all day.
"""

import os
import threading

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

import config  # noqa: E402


_ringing = False
_lock = threading.Lock()


def is_ringing():
    return _ringing


def alarm():
    global _ringing

    with _lock:
        if _ringing:
            return
        print("Alarm is going off.")

        if not config.ALARM_SOUND.exists():
            print(f"[alarm] Sound file missing: {config.ALARM_SOUND}")
            return

        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(str(config.ALARM_SOUND))
        pygame.mixer.music.play(loops=-1)
        _ringing = True

    timer = threading.Timer(config.ALARM_MAX_MINUTES * 60, turn_off_alarm)
    timer.daemon = True
    timer.start()


def turn_off_alarm():
    global _ringing

    with _lock:
        was_ringing = _ringing
        _ringing = False
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()

    if was_ringing:
        print("Alarm turned off.")
    return was_ringing
