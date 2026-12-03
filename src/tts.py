"""
Text to speech with Piper. Paths come from config.py / .env.
"""

import subprocess
import wave
from pathlib import Path

import config


def add_leading_silence(wav_path, silence_seconds=0.5):
    """Some HDMI outputs clip the first half-second of audio; pad it."""
    temp_path = str(wav_path) + ".temp.wav"

    with wave.open(str(wav_path), "rb") as source:
        params = source.getparams()
        frames = source.readframes(source.getnframes())

    silence_frames = int(params.framerate * silence_seconds)
    silence = b"\x00" * silence_frames * params.sampwidth * params.nchannels

    with wave.open(temp_path, "wb") as output:
        output.setparams(params)
        output.writeframes(silence + frames)

    Path(temp_path).replace(wav_path)


def _play(wav_path):
    if config.SYSTEM == "Windows":
        subprocess.run(
            ["powershell", "-Command", f"(New-Object Media.SoundPlayer '{wav_path}').PlaySync()"],
            check=True,
        )
    else:
        command = ["aplay", "-q"]
        if config.APLAY_DEVICE:
            command += ["-D", config.APLAY_DEVICE]
        subprocess.run(command + [str(wav_path)], check=True)


def speak(text):
    print(f"Luna: {text}")

    if not config.PIPER_BIN.exists():
        print(f"[tts] Piper not found at {config.PIPER_BIN} - set PIPER_BIN in .env")
        return
    if not config.PIPER_MODEL.exists():
        print(f"[tts] Voice not found at {config.PIPER_MODEL} - set PIPER_MODEL in .env")
        return

    try:
        subprocess.run(
            [
                str(config.PIPER_BIN),
                "--model", str(config.PIPER_MODEL),
                "--output_file", str(config.TTS_OUTPUT),
            ],
            input=text.encode("utf-8"),
            check=True,
            capture_output=True,
        )
        add_leading_silence(config.TTS_OUTPUT)
        _play(config.TTS_OUTPUT)
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or b"").decode(errors="ignore").strip()
        print(f"[tts] Failed: {error} {stderr}")
