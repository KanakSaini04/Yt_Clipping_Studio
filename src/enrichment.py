"""Emotion detection, emotion FX presets, background music lookup, and related image fetcher."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT

ASSETS_BGM_DIR = PROJECT_ROOT / "assets" / "bgm"
ASSETS_BROLL_DIR = PROJECT_ROOT / "assets" / "broll"

EMOTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "shock": (
        "crazy", "insane", "unbelievable", "shocked", "shocking", "never", "secret",
        "exposed", "banned", "impossible", "wait", "actually", "truth", "hidden", "wtf",
        "no way", "oh my god", "breaking", "disaster", "crash", "incident", "scandal",
    ),
    "intense": (
        "war", "fight", "kill", "dead", "danger", "dangerous", "attack", "fear",
        "angry", "hate", "brutal", "destroyed", "risk", "threat", "arrested", "police",
        "crime", "rob", "heist", "prison", "fail", "wrong", "problem", "warning",
    ),
    "funny": (
        "laugh", "funny", "hilarious", "joke", "bro", "literally", "wild", "dumb",
        "weird", "ridiculous", "meme", "chill", "clown", "embarrassing", "awkward",
    ),
    "sad": (
        "sad", "cry", "lost", "died", "death", "regret", "pain", "hurt", "broken",
        "sorry", "miss", "alone", "depressed", "tragic", "terrible", "worst", "gone",
    ),
    "inspirational": (
        "dream", "success", "win", "winning", "discipline", "focus", "future", "hope",
        "believe", "build", "learn", "growth", "great", "best", "advice", "life",
        "purpose", "consistency", "mindset", "respect", "love", "happy", "peace",
    ),
}

# Subtle, clean FFmpeg video color/contrast/vignette filters per emotion
EMOTION_FX: dict[str, str] = {
    "shock": "eq=contrast=1.09:saturation=1.12,vignette=angle=PI/5",
    "intense": "eq=contrast=1.12:brightness=-0.03:saturation=0.88,vignette=angle=PI/4",
    "funny": "eq=contrast=1.04:brightness=0.02:saturation=1.15",
    "sad": "eq=contrast=1.02:brightness=-0.04:saturation=0.68,vignette=angle=PI/5",
    "inspirational": "eq=contrast=1.05:brightness=0.02:saturation=1.08",
    "calm": "eq=contrast=1.03:saturation=1.02",
}

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "your", "have", "what",
    "when", "where", "which", "about", "there", "their", "would", "could", "should",
    "really", "actually", "just", "like", "know", "think", "going", "want", "been",
    "were", "they", "them", "then", "than", "into", "over", "also", "very", "more",
    "some", "time", "only", "make", "made", "take", "right", "well", "because", "people",
    "thing", "things", "something", "everything", "nothing", "yeah", "okay", "look",
    "said", "mean", "good", "bad", "great", "here", "back", "down", "even", "still",
    "much", "many", "first", "last", "next", "after", "before", "being", "does", "didn",
}


def detect_emotion(text: str, energy_score: float = 0.0) -> str:
    """Classify clip emotion using local keywords + punctuation + audio energy."""
    low = text.lower()
    scores: dict[str, float] = {k: 0.0 for k in EMOTION_KEYWORDS}
    for emotion, words in EMOTION_KEYWORDS.items():
        for w in words:
            if w in low:
                scores[emotion] += 1.0

    exclamations = text.count("!")
    questions = text.count("?")
    if exclamations >= 2:
        scores["shock"] += 1.0
    if questions >= 2:
        scores["shock"] += 0.5
    if energy_score >= 70.0:
        scores["intense"] += 0.8
        scores["shock"] += 0.6

    best_emotion, best_score = max(scores.items(), key=lambda kv: kv[1])
    return best_emotion if best_score > 0 else "calm"


def find_bgm_track(emotion: str) -> Path | None:
    """Look for a local royalty-free BGM file matching the clip emotion."""
    ASSETS_BGM_DIR.mkdir(parents=True, exist_ok=True)
    exts = (".mp3", ".wav", ".m4a", ".ogg")
    candidates = [emotion, "default"]
    for stem in candidates:
        for ext in exts:
            p = ASSETS_BGM_DIR / f"{stem}{ext}"
            if p.exists() and p.stat().st_size > 1000:
                return p
    return None


def extract_visual_queries(clip_text: str, source_title: str, max_queries: int = 2) -> list[str]:
    """Extract entity/topic phrases from the clip transcript for related image lookup."""
    queries: list[str] = []
    # 1. Multi-word capitalized proper nouns (e.g. "Vice City", "Pankaj Tripathi", "Silicon Valley")
    for match in re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b", clip_text):
        cleaned = match.strip()
        if len(cleaned) >= 5 and cleaned.lower() not in queries:
            queries.append(cleaned)
        if len(queries) >= max_queries:
            return queries

    # 2. Fallback: high-signal nouns from transcript + source title
    tokens = re.findall(r"\b[a-zA-Z]{5,}\b", clip_text)
    freq: dict[str, int] = {}
    for t in tokens:
        tl = t.lower()
        if tl in _STOPWORDS:
            continue
        freq[tl] = freq.get(tl, 0) + 1
    top_words = [w for w, _ in sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    if top_words:
        q = " ".join(top_words[:2])
        if q not in queries:
            queries.append(q)
    elif source_title:
        clean_title = re.sub(r"[^a-zA-Z0-9\s]+", " ", source_title).strip()
        words = [w for w in clean_title.split() if len(w) >= 4][:3]
        if words:
            queries.append(" ".join(words))
    return queries[:max_queries]


def _fetch_wikimedia_image(query: str, out_path: Path) -> Path | None:
    """Fetch a public/freely licensed related image via Wikimedia Commons API (no key needed)."""
    try:
        params = urllib.parse.urlencode(
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",  # File namespace
                "gsrlimit": "5",
                "gsrsearch": f"{query} filetype:bitmap",
                "prop": "imageinfo",
                "iiprop": "url|mime|size",
                "iiurlwidth": "960",
            }
        )
        url = f"https://commons.wikimedia.org/w/api.php?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Yt_Clipping/1.0 (local research tool)"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        pages = list((data.get("query") or {}).get("pages", {}).values())
        for page in pages:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime", ""))
            if mime not in ("image/jpeg", "image/png"):
                continue
            w = int(info.get("width") or 0)
            h = int(info.get("height") or 0)
            if w < 320 or h < 200:
                continue
            img_url = info.get("thumburl") or info.get("url")
            if not img_url:
                continue
            img_req = urllib.request.Request(img_url, headers={"User-Agent": "Yt_Clipping/1.0"})
            with urllib.request.urlopen(img_req, timeout=10) as img_resp:
                raw = img_resp.read()
            if len(raw) < 4096:
                continue
            ext = ".png" if mime == "image/png" else ".jpg"
            final_path = out_path.with_suffix(ext)
            final_path.write_bytes(raw)
            return final_path
    except Exception:
        return None
    return None


def find_or_fetch_broll(
    clip_text: str,
    source_title: str,
    cache_dir: Path,
    auto_fetch: bool = True,
) -> list[dict[str, Any]]:
    """Find local B-roll image or fetch one related image from Wikimedia Commons."""
    ASSETS_BROLL_DIR.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    queries = extract_visual_queries(clip_text, source_title, max_queries=2)
    results: list[dict[str, Any]] = []

    # 1. Check user-dropped local images in assets/broll/ matching keywords
    local_files = [
        p for p in ASSETS_BROLL_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    ]
    for q in queries:
        ql = q.lower()
        for lf in local_files:
            if any(tok in lf.stem.lower() for tok in ql.split() if len(tok) >= 4):
                results.append({"query": q, "path": lf, "source": "local"})
                break
        if results:
            return results

    # 2. Auto-fetch related image from Wikimedia Commons if enabled
    if auto_fetch:
        for i, q in enumerate(queries):
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", q.lower()).strip("_")[:40] or f"topic_{i}"
            existing = list(cache_dir.glob(f"{slug}.*"))
            if existing:
                results.append({"query": q, "path": existing[0], "source": "cache"})
                break
            fetched = _fetch_wikimedia_image(q, cache_dir / slug)
            if fetched is not None:
                results.append({"query": q, "path": fetched, "source": "wikimedia"})
                break
    return results


def enrich_clip(
    clip: dict[str, Any],
    source_meta: dict[str, Any],
    job_dir: Path,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Compute emotion, optional FX filter, optional BGM track, and optional B-roll image."""
    en_cfg = cfg.get("enrichment", {})
    if not en_cfg.get("enabled", True):
        return {
            "emotion": "calm",
            "emotion_fx": "",
            "bgm_path": None,
            "broll": [],
            "broll_duration_sec": 3.5,
        }

    clip_text = str(clip.get("text") or clip.get("hook_title") or "")
    energy_score = float(clip.get("energy_score", 0.0))
    emotion = detect_emotion(clip_text, energy_score=energy_score)
    fx_enabled = bool(en_cfg.get("emotion_fx", True))
    bgm_path = find_bgm_track(emotion) if en_cfg.get("bgm_enabled", True) else None
    broll = find_or_fetch_broll(
        clip_text=clip_text,
        source_title=str(source_meta.get("title", "")),
        cache_dir=job_dir / "broll",
        auto_fetch=bool(en_cfg.get("auto_fetch_images", True)),
    )
    return {
        "emotion": emotion,
        "emotion_fx": EMOTION_FX.get(emotion, "") if fx_enabled else "",
        "bgm_path": bgm_path,
        "broll": broll,
        "broll_duration_sec": float(en_cfg.get("broll_duration_sec", 3.5)),
        "bgm_volume": float(en_cfg.get("bgm_volume", 0.10)),
    }
