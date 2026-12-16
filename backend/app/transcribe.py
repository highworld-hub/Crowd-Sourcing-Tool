"""Transcription of video sound and voice notes, on this server (faster-whisper, an open Whisper model).

Nothing is sent anywhere: the model runs here. It's downloaded once, on first use, from Hugging Face
into KWELI_WHISPER_MODELS_DIR. English and Kiswahili are both recognised; the language is detected.
Kiswahili is less accurate than English, especially with the smaller models, so the desk sees the
transcript as a guide and listens when it matters.

Models (KWELI_WHISPER_MODEL): tiny and base are fast but rough; small (default) is a fair balance on an
ordinary server; medium is noticeably better for Kiswahili but needs about 3 GB of memory and is slower.
"""

import logging
import subprocess
from functools import lru_cache

from .config import Settings

log = logging.getLogger(__name__)

LANGUAGES = ("en", "sw")  # the languages reports come in
CLEARLY_OTHER = 0.5  # the recording is taken to be in the other language only above this score


class TranscriptionFailed(Exception):
    pass


@lru_cache(maxsize=2)
def _model(name: str, folder: str):
    from faster_whisper import WhisperModel  # imported here: it's large, and only needed for recordings

    return WhisperModel(name, device="cpu", compute_type="int8", download_root=folder)


def _decode(path: str):
    """The sound as 16 kHz mono samples, decoded by FFmpeg (faster-whisper's own decoder breaks with
    newer PyAV releases, and FFmpeg is already on the server for videos)."""
    import numpy as np

    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        capture_output=True,
        timeout=300,
        check=False,
    )
    if out.returncode != 0 or not out.stdout:
        raise TranscriptionFailed("couldn't decode the sound: " + out.stderr.decode(errors="replace")[-200:])
    return np.frombuffer(out.stdout, np.int16).astype(np.float32) / 32768.0


def transcribe_file(path: str, settings: Settings, hint: str | None = None) -> dict:
    """{"text", "language", "language_probability", "segments", "model"} for an audio or video file."""
    try:
        model = _model(settings.whisper_model, settings.whisper_models_dir)
        audio = _decode(path)
        # Reports come in English or Kiswahili. Left to itself the model can misread short or noisy
        # Kiswahili as another language entirely, so it chooses between these two only.
        _lang, _p, all_probs = model.detect_language(audio, vad_filter=True)
        probs = {code: p for code, p in all_probs if code in LANGUAGES}
        other = {"en": "sw", "sw": "en"}.get(hint or "")
        if hint in LANGUAGES and probs.get(other, 0) < CLEARLY_OTHER:
            # Follow the language the reporter chose for the form, unless the recording is clearly in
            # the other one. Tests showed the automatic guess can fail badly on Kiswahili.
            language = hint
        else:
            language = max(probs, key=probs.get) if probs else "sw"
        total = sum(probs.values()) or 1.0
        segments, info = model.transcribe(audio, language=language, beam_size=5, vad_filter=True)
        parts = [
            {"start": round(s.start, 1), "end": round(s.end, 1), "text": s.text.strip()}
            for s in segments
            if s.text.strip()
        ]
    except Exception as exc:  # a missing model download, a damaged file, out of memory
        log.warning("Transcription failed: %s", exc)
        raise TranscriptionFailed(str(exc)[:300]) from exc
    return {
        "text": " ".join(p["text"] for p in parts).strip(),
        "language": language,
        "language_probability": round(float(probs.get(language, 0)) / total, 2),
        "segments": parts[:400],
        "model": f"faster-whisper {settings.whisper_model}",
    }
