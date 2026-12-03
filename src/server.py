"""
Windows AI server (temporary home - this moves to the GTX 1070 box later).

    POST /text   ?prompt=...        -> model reply
    POST /voice  (multipart audio)  -> transcript + model reply

Settings come from .env: STRATA_URL, STRATA_API_KEY, STRATA_MODEL,
WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE.
"""

import os

import requests
from fastapi import FastAPI, File, UploadFile
from faster_whisper import WhisperModel

import config  # noqa: F401  (loads .env)


STRATA_URL = os.getenv("STRATA_URL", "http://localhost:8080/v1/chat/completions")
STRATA_KEY = os.getenv("STRATA_API_KEY", "")
STRATA_MODEL = os.getenv("STRATA_MODEL", "qwen3.8-flash-next-gyro-gyro-s")

# On the GTX 1070 later, use WHISPER_COMPUTE=int8 (Pascal is very slow at float16).
whisper = WhisperModel(
    os.getenv("WHISPER_MODEL", "small"),
    device=os.getenv("WHISPER_DEVICE", "cuda"),
    compute_type=os.getenv("WHISPER_COMPUTE", "float16"),
)

app = FastAPI()


def ask_model(text):
    headers = {"Content-Type": "application/json"}
    if STRATA_KEY:
        headers["Authorization"] = f"Bearer {STRATA_KEY}"

    resp = requests.post(
        STRATA_URL,
        headers=headers,
        json={
            "model": STRATA_MODEL,
            "messages": [{"role": "user", "content": text}],
            "max_tokens": 200,
        },
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


@app.post("/text")
async def text(prompt: str):
    return {"text": ask_model(prompt)}


@app.post("/voice")
async def voice(file: UploadFile = File(...)):
    # Transcribe the uploaded audio itself (previously this passed the filename).
    segments, _ = whisper.transcribe(file.file)
    transcript = " ".join(s.text for s in segments).strip()
    return {"transcript": transcript, "text": ask_model(transcript) if transcript else ""}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)
