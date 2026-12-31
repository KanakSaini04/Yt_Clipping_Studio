"""Viral hook & retention scorer (local heuristics + audio energy + optional Ollama/Gemini LLM)."""

from __future__ import annotations

import json
import os
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np
import requests

HOOK_PATTERNS = [
    r"\b(secret|nobody tells you|no one tells you|stop doing|don't ever|never do)\b",
    r"\b(the truth about|here's why|this is why|biggest mistake|worst mistake)\b",
    r"\b(how to|changed my life|game changer|insane|crazy|unbelievable|shocking)\b",
    r"\b(wait till|watch this|listen to this|plot twist|the problem is|actually)\b",
    r"\b(billion|million|thousand|percent|%|10x|100%|\$\d+)\b",
    r"\b(why|what if|did you know|have you ever|imagine)\b",
]

CONTRAST_WORDS = {
    "but", "however", "actually", "instead", "except", "wrong", "truth",
    "never", "always", "everyone", "nobody", "finally", "suddenly", "mistake",
}


def _compute_audio_energy_per_sec(wav_path: Path) -> np.ndarray:
    """Compute normalized RMS energy per second from 16kHz mono WAV."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        n_sec = max(1, int(len(samples) // rate))
        trimmed = samples[: n_sec * rate].reshape(n_sec, rate)
        rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-12)
        p95 = float(np.percentile(rms, 95)) or 1.0
        return np.clip(rms / p95, 0.0, 1.5)
    except Exception:
        return np.ones(1, dtype=np.float32)


def _score_candidate_local(
    text: str,
    opening_text: str,
    start: float,
    end: float,
    word_count: int,
    energy: np.ndarray,
) -> tuple[float, list[str]]:
    """Score a candidate clip window (0..100) using retention-driven signals."""
    duration = max(1.0, end - start)
    reasons: list[str] = []
    score = 35.0

    # 1. Opening hook strength (first ~6 seconds)
    low_open = opening_text.lower()
    open_hits = sum(1 for pat in HOOK_PATTERNS if re.search(pat, low_open))
    if open_hits:
        pts = min(22.0, open_hits * 9.0)
        score += pts
        reasons.append(f"strong opening hook ({open_hits} signal{'s' if open_hits > 1 else ''})")

    if "?" in opening_text:
        score += 7.0
        reasons.append("curiosity question opening")

    # 2. Full-clip intrigue & numbers
    low_all = text.lower()
    all_hits = sum(1 for pat in HOOK_PATTERNS if re.search(pat, low_all))
    score += min(12.0, all_hits * 2.5)

    words_clean = re.findall(r"[a-z']+", low_all)
    contrast_hits = sum(1 for w in words_clean if w in CONTRAST_WORDS)
    if contrast_hits >= 2:
        score += min(8.0, contrast_hits * 1.5)
        reasons.append("tension/contrast phrasing")

    # 3. Speech pacing (sweet spot: 2.3 - 3.6 words/sec)
    wps = word_count / duration
    if 2.3 <= wps <= 3.8:
        score += 10.0
        reasons.append(f"tight pacing ({wps:.1f} w/s)")
    elif 1.8 <= wps <= 4.3:
        score += 5.0

    # 4. Audio energy / excitement spike
    s_idx = min(len(energy) - 1, max(0, int(start)))
    e_idx = min(len(energy), max(s_idx + 1, int(end)))
    seg_energy = energy[s_idx:e_idx]
    mean_e = float(np.mean(seg_energy))
    peak_e = float(np.max(seg_energy))
    score += min(12.0, mean_e * 8.0 + (peak_e - mean_e) * 4.0)
    if peak_e >= 0.95:
        reasons.append("high-energy peak")

    # 5. Clean ending punctuation
    if text.rstrip().endswith((".", "!", "?")):
        score += 4.0

    # 6. Sweet-spot duration bonus (30-48s)
    if 28.0 <= duration <= 50.0:
        score += 5.0

    return round(min(100.0, max(0.0, score)), 1), reasons


def _make_short_hook_title(text: str) -> str:
    """Create a punchy 5-8 word hook banner from the opening sentence."""
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0]
    first = re.sub(r"\s+", " ", first).strip(" \"'.,;:")
    words = first.split()
    if len(words) > 8:
        first = " ".join(words[:8]) + "..."
    return first.upper() if first else "WAIT FOR THIS"


def _build_candidates(
    segments: list[dict[str, Any]],
    energy: np.ndarray,
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    c_cfg = cfg.get("clipping", {})
    min_d = float(c_cfg.get("min_duration_sec", 22))
    max_d = float(c_cfg.get("max_duration_sec", 58))
    candidates: list[dict[str, Any]] = []

    n = len(segments)
    for i in range(n):
        start = float(segments[i]["start"])
        texts: list[str] = []
        word_count = 0
        for j in range(i, n):
            end = float(segments[j]["end"])
            dur = end - start
            if dur > max_d:
                break
            texts.append(segments[j]["text"])
            word_count += len(segments[j].get("words") or segments[j]["text"].split())
            if dur >= min_d:
                full_text = " ".join(texts).strip()
                opening_text = " ".join(texts[:2]).strip()
                score, reasons = _score_candidate_local(
                    full_text, opening_text, start, end, word_count, energy
                )
                candidates.append(
                    {
                        "start": round(start, 2),
                        "end": round(end, 2),
                        "duration": round(dur, 2),
                        "text": full_text,
                        "opening_text": opening_text,
                        "local_score": score,
                        "score": score,
                        "reasons": reasons,
                        "hook_title": _make_short_hook_title(opening_text),
                    }
                )
    return candidates


def _refine_with_ollama(
    candidates: list[dict[str, Any]],
    source_title: str,
    cfg: dict[str, Any],
) -> list[dict[str, Any]] | None:
    s_cfg = cfg.get("scoring", {})
    url = s_cfg.get("ollama_url", "http://localhost:11434/api/generate")
    model = s_cfg.get("ollama_model", "llama3.2")
    top = sorted(candidates, key=lambda x: x["local_score"], reverse=True)[:12]
    if not top:
        return None

    numbered = "\n".join(
        f"[{i}] ({c['start']}s-{c['end']}s, {c['duration']}s): {c['text'][:420]}"
        for i, c in enumerate(top)
    )
    prompt = (
        f"You are a viral YouTube Shorts editor. Source video: '{source_title}'.\n"
        "Rate each clip candidate from 0 to 100 for scroll-stopping hook, curiosity, emotion, and complete payoff.\n"
        "Return ONLY valid JSON array: "
        '[{"index":0,"score":88,"hook_title":"MAX 7 WORDS UPPERCASE","reason":"short reason"}]\n\n'
        f"Candidates:\n{numbered}"
    )
    try:
        resp = requests.post(
            url,
            json={"model": model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=25,
        )
        if resp.status_code != 200:
            return None
        raw = resp.json().get("response", "").strip()
        ratings = json.loads(raw)
        if not isinstance(ratings, list):
            return None
        for r in ratings:
            idx = int(r.get("index", -1))
            if 0 <= idx < len(top):
                llm_s = float(r.get("score", top[idx]["local_score"]))
                top[idx]["score"] = round(0.55 * llm_s + 0.45 * top[idx]["local_score"], 1)
                if r.get("hook_title"):
                    top[idx]["hook_title"] = str(r["hook_title"]).strip()[:55].upper()
                if r.get("reason"):
                    top[idx]["reasons"].insert(0, str(r["reason"]))
        return top
    except Exception:
        return None


def _refine_with_gemini(
    candidates: list[dict[str, Any]],
    source_title: str,
    cfg: dict[str, Any],
) -> list[dict[str, Any]] | None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    s_cfg = cfg.get("scoring", {})
    model = s_cfg.get("gemini_model", "gemini-2.5-flash")
    top = sorted(candidates, key=lambda x: x["local_score"], reverse=True)[:12]
    if not top:
        return None

    numbered = "\n".join(
        f"[{i}] ({c['start']}s-{c['end']}s, {c['duration']}s): {c['text'][:420]}"
        for i, c in enumerate(top)
    )
    prompt = (
        f"You are a viral YouTube Shorts editor. Source video: '{source_title}'.\n"
        "Rate each clip candidate 0-100 for scroll-stopping hook, curiosity, pacing, and complete payoff. "
        "Respond ONLY with a JSON array of objects: "
        '[{"index":0,"score":90,"hook_title":"MAX 7 WORDS UPPERCASE","reason":"short reason"}].\n\n'
        f"Candidates:\n{numbered}"
    )
    try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        resp = requests.post(
            endpoint,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=25,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        raw = data["candidates"][0]["content"]["parts"][0]["text"]
        ratings = json.loads(raw)
        if not isinstance(ratings, list):
            return None
        for r in ratings:
            idx = int(r.get("index", -1))
            if 0 <= idx < len(top):
                llm_s = float(r.get("score", top[idx]["local_score"]))
                top[idx]["score"] = round(0.60 * llm_s + 0.40 * top[idx]["local_score"], 1)
                if r.get("hook_title"):
                    top[idx]["hook_title"] = str(r["hook_title"]).strip()[:55].upper()
                if r.get("reason"):
                    top[idx]["reasons"].insert(0, str(r["reason"]))
        return top
    except Exception:
        return None


def select_viral_clips(
    transcript: dict[str, Any],
    source_meta: dict[str, Any],
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return top non-overlapping high-retention clips."""
    segments = transcript.get("segments", [])
    if not segments:
        return []

    wav_path = Path(transcript.get("wav_path", ""))
    energy = _compute_audio_energy_per_sec(wav_path) if wav_path.exists() else np.ones(1, dtype=np.float32)

    candidates = _build_candidates(segments, energy, cfg)
    if not candidates:
        return []

    mode = cfg.get("scoring", {}).get("mode", "hybrid")
    pool = candidates
    if mode in ("hybrid", "llm"):
        llm_pool = _refine_with_gemini(candidates, source_meta.get("title", ""), cfg)
        if llm_pool:
            print("[hook_scorer] Refined rankings with Gemini API.")
            pool = llm_pool
        else:
            ollama_pool = _refine_with_ollama(candidates, source_meta.get("title", ""), cfg)
            if ollama_pool:
                print("[hook_scorer] Refined rankings with local Ollama.")
                pool = ollama_pool
            else:
                print("[hook_scorer] Using local viral-hook + audio-energy scorer.")

    c_cfg = cfg.get("clipping", {})
    target = int(c_cfg.get("target_clips", 3))
    min_gap = float(c_cfg.get("min_gap_between_clips_sec", 10))
    pad_before = float(c_cfg.get("padding_before_sec", 0.35))
    pad_after = float(c_cfg.get("padding_after_sec", 0.55))
    max_dur_src = float(source_meta.get("duration") or transcript.get("duration") or 0.0)

    selected: list[dict[str, Any]] = []
    for cand in sorted(pool, key=lambda x: x["score"], reverse=True):
        s, e = cand["start"], cand["end"]
        overlaps = any(not (e + min_gap <= prev["raw_start"] or s >= prev["raw_end"] + min_gap) for prev in selected)
        if overlaps:
            continue
        padded_s = max(0.0, s - pad_before)
        padded_e = min(max_dur_src, e + pad_after) if max_dur_src > 0 else e + pad_after
        selected.append(
            {
                **cand,
                "raw_start": s,
                "raw_end": e,
                "start": round(padded_s, 2),
                "end": round(padded_e, 2),
                "duration": round(padded_e - padded_s, 2),
            }
        )
        if len(selected) >= target:
            break

    return sorted(selected, key=lambda x: x["start"])
