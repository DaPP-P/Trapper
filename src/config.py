"""
Central configuration for Luna.

Every setting can be overridden in the project's .env file, so the same code
runs on the Windows PC and on the Raspberry Pi without edits.
"""

import os
import platform
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

SYSTEM = platform.system()  # "Windows" or "Linux"
HOME = Path.home()


def _env(name, default=None):
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _first_existing(*candidates):
    """Return the first path that exists, or the first candidate if none do."""
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return Path(candidate)
    return Path(candidates[0])


# --- General -----------------------------------------------------------------

USER_NAME = _env("LUNA_USER_NAME", "Daniel")
LOCATION = _env("LUNA_LOCATION", "Auckland")

# Words Vosk might hear when you say "Luna".
WAKE_WORDS = [
    w.strip().lower()
    for w in _env("LUNA_WAKE_WORDS", "luna,lunar,loona,luna's").split(",")
    if w.strip()
]

# Optional daily alarm, e.g. LUNA_DAILY_ALARM=06:45
DAILY_ALARM = _env("LUNA_DAILY_ALARM")

DATA_DIR = Path(_env("LUNA_DATA_DIR", PROJECT_ROOT / "data"))
ALARMS_FILE = DATA_DIR / "alarms.json"


# --- Microphone / speech recognition ----------------------------------------

MIC_NAME = _env("LUNA_MIC_NAME", "Snowball")
VOSK_MODEL_PATH = Path(
    _env("VOSK_MODEL_PATH", PROJECT_ROOT / "models" / "vosk-model-small-en-us-0.15")
)


# --- Text to speech (Piper) --------------------------------------------------

if SYSTEM == "Windows":
    PIPER_BIN = Path(_env("PIPER_BIN", PROJECT_ROOT / "piper" / "piper.exe"))
    PIPER_MODEL = Path(
        _env("PIPER_MODEL", PROJECT_ROOT / "piper-voices" / "en_US-lessac-medium.onnx")
    )
    TTS_OUTPUT = PROJECT_ROOT / "luna-output.wav"
else:
    PIPER_BIN = Path(
        _env("PIPER_BIN")
        or _first_existing(
            HOME / "piper" / "piper",
            HOME / "piper" / "piper" / "piper",
            PROJECT_ROOT / "piper" / "piper",
        )
    )
    PIPER_MODEL = Path(
        _env("PIPER_MODEL")
        or _first_existing(
            HOME / "piper-voices" / "en_US-lessac-medium.onnx",
            HOME / "piper" / "en_US-lessac-medium.onnx",
            PROJECT_ROOT / "piper-voices" / "en_US-lessac-medium.onnx",
        )
    )
    TTS_OUTPUT = Path("/tmp/luna-output.wav")

# Optional ALSA device for aplay, e.g. "plughw:1,0". Empty = system default.
APLAY_DEVICE = _env("LUNA_APLAY_DEVICE")


# --- Alarm -------------------------------------------------------------------

ALARM_SOUND = Path(_env("LUNA_ALARM_SOUND", PROJECT_ROOT / "media" / "alarm_sound.mp3"))
ALARM_MAX_MINUTES = int(_env("LUNA_ALARM_MAX_MINUTES", "10"))


# --- Spotify -----------------------------------------------------------------

# The Spotify Connect device Luna plays on. On the Pi this is the name you give
# Raspotify ("Luna"); on Windows it's your PC's name.
SPOTIFY_DEVICE = _env(
    "SPOTIFY_DEVICE", "DESKTOP-COUG4J8" if SYSTEM == "Windows" else "Luna"
)
SPOTIFY_CACHE = Path(_env("SPOTIFY_CACHE", PROJECT_ROOT / ".cache"))
