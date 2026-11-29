"""Step 2: speech -> text with per-word timestamps (runs locally, free)."""
import logging
import subprocess
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

log = logging.getLogger(__name__)
_models = {}


def load_audio(path: Path, sr: int = 16000):
    """Decode audio with ffmpeg (avoids PyAV version problems)."""
    cmd = ["ffmpeg", "-nostdin", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32)


def transcribe(path: Path, model_size: str = "small"):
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
    log.info("Transcribed %d segments (language: %s)", len(out), info.language)
    return out
