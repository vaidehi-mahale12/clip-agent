"""Step 2: speech -> text with per-word timestamps.

Two engines:
  groq  - sends a small mp3 of the audio to Groq's hosted Whisper. ~10-20x faster. (default)
  local - faster-whisper on your own CPU/GPU. Free, offline, slower.
If Groq fails (no key, rate limit, file too big) it falls back to local automatically.
"""
import logging
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
_models = {}

DEFAULT_CFG = {
    "engine": "groq",
    "model": "whisper-large-v3-turbo",
    "base_url": "https://api.groq.com/openai/v1",
    "api_key_env": "LLM_API_KEY",
}
GROQ_MAX_BYTES = 24 * 1024 * 1024  # free tier limit is 25 MB


# ---------- shared ----------
def load_audio(path: Path, sr: int = 16000):
    """Decode audio with ffmpeg (avoids PyAV version problems)."""
    cmd = ["ffmpeg", "-nostdin", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32)


def transcribe(path: Path, model_size: str = "small", tcfg: dict | None = None):
    cfg = {**DEFAULT_CFG, **(tcfg or {})}
    engine = os.environ.get("TRANSCRIBE_ENGINE", cfg["engine"])
    if engine == "groq":
        if os.environ.get(cfg["api_key_env"]):
            try:
                return transcribe_groq(path, cfg)
            except Exception as ex:
                log.warning("Groq transcription failed (%s). Falling back to local Whisper.", str(ex)[:200])
        else:
            log.warning("No %s set, using local Whisper.", cfg["api_key_env"])
    return transcribe_local(path, model_size)


# ---------- Groq (cloud) ----------
def _as_dict(obj):
    if isinstance(obj, dict):
        return obj
    for attr in ("model_dump", "to_dict"):
        if hasattr(obj, attr):
            return getattr(obj, attr)()
    return dict(obj.__dict__)


def segments_from_verbose(data: dict):
    """Turn Whisper verbose_json into our format: segments, each holding its words."""
    segs = [
        {"start": float(s["start"]), "end": float(s["end"]), "text": str(s.get("text", "")).strip(), "words": []}
        for s in (data.get("segments") or [])
    ]
    words = [
        {"start": float(w["start"]), "end": float(w["end"]), "word": str(w.get("word", "")).strip()}
        for w in (data.get("words") or [])
        if str(w.get("word", "")).strip()
    ]
    if not segs and words:  # no segments returned: build ~12-word chunks
        for i in range(0, len(words), 12):
            chunk = words[i:i + 12]
            segs.append({"start": chunk[0]["start"], "end": chunk[-1]["end"],
                         "text": " ".join(w["word"] for w in chunk), "words": []})
    for w in words:  # put each word into the segment it falls in (or the nearest one)
        mid = (w["start"] + w["end"]) / 2
        best = min(segs, key=lambda s: 0 if s["start"] <= mid <= s["end"] else min(abs(mid - s["start"]), abs(mid - s["end"])))
        best["words"].append(w)
    return [s for s in segs if s["text"]]


def transcribe_groq(path: Path, cfg: dict):
    from openai import OpenAI

    with tempfile.TemporaryDirectory() as tmp:
        mp3 = Path(tmp) / "audio.mp3"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "libmp3lame", "-b:a", "32k", str(mp3)],
            capture_output=True, check=True,
        )
        size = mp3.stat().st_size
        if size > GROQ_MAX_BYTES:
            raise RuntimeError(f"audio is {size / 1e6:.0f} MB, over Groq's 25 MB limit")
        log.info("Transcribing with Groq %s (%.1f MB audio)...", cfg["model"], size / 1e6)
        client = OpenAI(base_url=cfg["base_url"], api_key=os.environ[cfg["api_key_env"]], max_retries=3)
        with open(mp3, "rb") as f:
            resp = client.audio.transcriptions.create(
                file=f, model=cfg["model"], response_format="verbose_json",
                timestamp_granularities=["word", "segment"], temperature=0.0,
            )
    data = _as_dict(resp)
    segs = segments_from_verbose(data)
    if not segs:
        raise RuntimeError("Groq returned an empty transcript")
    if not any(s["words"] for s in segs):
        raise RuntimeError("Groq returned no word timestamps")
    log.info("Transcribed %d segments with Groq (language: %s)", len(segs), data.get("language"))
    return segs


# ---------- local ----------
def transcribe_local(path: Path, model_size: str = "small"):
    from faster_whisper import WhisperModel

    if model_size not in _models:
        log.info("Loading Whisper model '%s' (first time downloads it)...", model_size)
        _models[model_size] = WhisperModel(model_size, device="auto", compute_type="int8")
    model = _models[model_size]

    audio = load_audio(path)
    segments, info = model.transcribe(audio, word_timestamps=True, vad_filter=True)
    out = []
    for s in segments:
        out.append(
            {
                "start": s.start,
                "end": s.end,
                "text": s.text.strip(),
                "words": [
                    {"start": w.start, "end": w.end, "word": w.word.strip()}
                    for w in (s.words or [])
                    if w.word.strip()
                ],
            }
        )
    log.info("Transcribed %d segments locally (language: %s)", len(out), info.language)
    return out
