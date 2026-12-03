"""
Offline speech recognition with Vosk.

The model and microphone are loaded once (previously the model was reloaded on
every listen() call, which took several seconds on the Pi). The microphone is
opened at its own native sample rate (the Blue Snowball reports 44,100 Hz) and
Vosk is told that rate, which avoids PortAudio "invalid sample rate" errors
on the Pi.
"""

import json
import queue
import time

import sounddevice as sd
from vosk import KaldiRecognizer, Model, SetLogLevel

import config


SetLogLevel(-1)  # silence Kaldi's start-up logging

_model = None
_mic_index = None
_sample_rate = None

audio_queue = queue.Queue(maxsize=50)


def find_microphone(name=config.MIC_NAME):
    devices = sd.query_devices()

    for index, device in enumerate(devices):
        if name.lower() in device["name"].lower() and device["max_input_channels"] > 0:
            print(f"Microphone: {device['name']} (device {index})")
            return index

    default_input = sd.default.device[0]
    if default_input is not None and default_input >= 0:
        print(f"Microphone '{name}' not found - using default input device {default_input}.")
        return default_input

    print("Available audio devices:")
    print(devices)
    raise RuntimeError(f"Could not find microphone: {name}")


def _load():
    global _model, _mic_index, _sample_rate

    if _model is None:
        if not config.VOSK_MODEL_PATH.exists():
            raise RuntimeError(
                f"Vosk model not found at {config.VOSK_MODEL_PATH}. "
                "Run scripts/pi/setup_pi.sh or set VOSK_MODEL_PATH in .env."
            )
        print("Loading Vosk model...")
        _model = Model(str(config.VOSK_MODEL_PATH))

    if _mic_index is None:
        _mic_index = find_microphone()
        _sample_rate = int(sd.query_devices(_mic_index)["default_samplerate"])
        print(f"Sample rate: {_sample_rate} Hz")


def _audio_callback(indata, frames, time_info, status):
    if status:
        print(f"Audio status: {status}")
    try:
        audio_queue.put_nowait(bytes(indata))
    except queue.Full:
        pass


def _clear_queue():
    while not audio_queue.empty():
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            break


def listen(timeout=None):
    """
    Listen until a phrase is recognised and return it as text.

    timeout: seconds to wait for speech before returning "" (None = forever).
    """
    _load()
    recognizer = KaldiRecognizer(_model, _sample_rate)
    _clear_queue()

    print("Listening...")
    started = time.monotonic()

    with sd.RawInputStream(
        samplerate=_sample_rate,
        blocksize=int(_sample_rate * 0.25),
        device=_mic_index,
        dtype="int16",
        channels=1,
        callback=_audio_callback,
    ):
        while True:
            if timeout is not None and time.monotonic() - started > timeout:
                text = json.loads(recognizer.FinalResult()).get("text", "").strip()
                if text:
                    print(f"You: {text}")
                return text

            try:
                data = audio_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if recognizer.AcceptWaveform(data):
                text = json.loads(recognizer.Result()).get("text", "").strip()
                if text:
                    print(f"You: {text}")
                    return text
