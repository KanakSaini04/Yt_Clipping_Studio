"""Word-level transcription using faster-whisper (tuned for RTX 2050 4GB VRAM with clean CPU fallback)."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np


def _extract_wav(video_path: Path, wav_path: Path) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg audio extraction failed:\n{res.stderr.strip()}")
    return wav_path


def _load_wav_float32(wav_path: Path) -> np.ndarray:
    """Load 16kHz mono PCM WAV directly as float32 numpy array (bypasses PyAV version bugs)."""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _pick_device(configured: str) -> tuple[str, str]:
    if configured == "cpu":
        return "cpu", "int8"
    if configured == "cuda":
        return "cuda", "int8"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "int8"
    except Exception:
        pass
    return "cpu", "int8"


def _run_whisper(
    model_size: str,
    device: str,
    compute_type: str,
    audio_np: np.ndarray,
    language: str | None,
    beam_size: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, float]:
    from faster_whisper import WhisperModel

    print(f"[transcriber] Loading faster-whisper '{model_size}' on {device} ({compute_type})...")
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments_gen, info = model.transcribe(
        audio_np,
        language=language,
        beam_size=beam_size,
        vad_filter=True,
        word_timestamps=True,
    )

    segments: list[dict[str, Any]] = []
    words: list[dict[str, Any]] = []
    for seg in segments_gen:
        seg_words = []
        for w in (seg.words or []):
            item = {
                "word": w.word.strip(),
                "start": round(float(w.start), 3),
                "end": round(float(w.end), 3),
                "prob": round(float(getattr(w, "probability", 1.0)), 3),
            }
            if item["word"]:
                seg_words.append(item)
                words.append(item)
        segments.append(
            {
                "id": seg.id,
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": seg.text.strip(),
                "words": seg_words,
            }
        )
    return segments, words, info.language, float(info.duration)


def transcribe_video(
    video_path: Path,
    job_dir: Path,
    cfg: dict[str, Any],
    force: bool = False,
) -> dict[str, Any]:
    """Return cached or freshly computed word-level transcript."""
    cache_path = job_dir / "transcript.json"
    wav_path = job_dir / "audio_16k.wav"

    if not wav_path.exists() or force:
        _extract_wav(video_path, wav_path)

    if cache_path.exists() and not force:
        with cache_path.open("r", encoding="utf-8") as f:
            return json.load(f)

    w_cfg = cfg.get("whisper", {})
    model_size = w_cfg.get("model_size", "small")
    device, fallback_compute = _pick_device(w_cfg.get("device", "auto"))
    compute_type = w_cfg.get("compute_type", fallback_compute)
    language = w_cfg.get("language")
    beam_size = int(w_cfg.get("beam_size", 5))
    audio_np = _load_wav_float32(wav_path)

    try:
        segments, words, lang, dur = _run_whisper(
            model_size, device, compute_type, audio_np, language, beam_size
        )
    except Exception as exc:
        if device != "cpu":
            print(f"[transcriber] CUDA failed ({exc}) -> falling back to CPU int8...")
            segments, words, lang, dur = _run_whisper(
                model_size, "cpu", "int8", audio_np, language, beam_size
            )
        else:
            raise

    payload = {
        "language": lang,
        "duration": round(dur, 3),
        "wav_path": str(wav_path),
        "segments": segments,
        "words": words,
    }
    with cache_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    return payload
