"""Source downloader using yt-dlp (supports YouTube, Twitch, Kick, etc.)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import WORK_DIR


def _slugify(value: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_")
    return cleaned[:max_len] or "video"


def _cookie_args(dl_cfg: dict[str, Any]) -> list[str]:
    """Optional yt-dlp cookie args for age-restricted YouTube videos."""
    cookies_file = str(dl_cfg.get("cookies_file") or "").strip()
    if cookies_file:
        p = Path(cookies_file)
        if p.exists():
            return ["--cookies", str(p)]
    browser = str(dl_cfg.get("cookies_from_browser") or "").strip()
    if browser:
        return ["--cookies-from-browser", browser]
    return []


def _extract_yt_id(url: str) -> str | None:
    m = re.search(r"(?:[?&]v=|youtu\.be/|youtube\.com/shorts/|youtube\.com/live/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


def download_source(url: str, cfg: dict[str, Any], force: bool = False) -> dict[str, Any]:
    """Download video and metadata JSON for a URL into work/<video_id>/."""
    dl_cfg = cfg.get("download", {})
    fmt = dl_cfg.get(
        "format",
        "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
    )
    cookie_args = _cookie_args(dl_cfg)

    # Fast offline cache hit BEFORE calling yt-dlp (avoids YouTube bot checks on cached videos)
    if not force:
        yt_id = _extract_yt_id(url)
        if yt_id:
            cached_dir = WORK_DIR / _slugify(f"Youtube_{yt_id}")
            cached_meta = cached_dir / "source_info.json"
            cached_video = cached_dir / "source.mp4"
            if cached_video.exists() and cached_meta.exists():
                with cached_meta.open("r", encoding="utf-8") as f:
                    cached = json.load(f)
                cached["video_path"] = str(cached_video)
                cached["job_dir"] = str(cached_dir)
                print("      Using cached source (offline, skipped yt-dlp).")
                return cached

    # Probe metadata first so we can reuse cached downloads cleanly
    probe_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        *cookie_args,
        "--dump-single-json",
        "--skip-download",
        url,
    ]
    probe = subprocess.run(probe_cmd, capture_output=True, text=True)
    if probe.returncode != 0:
        raise RuntimeError(f"yt-dlp metadata probe failed:\n{probe.stderr.strip()}")

    info = json.loads(probe.stdout)
    video_id = _slugify(f"{info.get('extractor_key', 'src')}_{info.get('id', 'unknown')}")
    job_dir = WORK_DIR / video_id
    job_dir.mkdir(parents=True, exist_ok=True)

    meta_path = job_dir / "source_info.json"
    video_path = job_dir / "source.mp4"

    if video_path.exists() and meta_path.exists() and not force:
        with meta_path.open("r", encoding="utf-8") as f:
            cached = json.load(f)
        cached["video_path"] = str(video_path)
        cached["job_dir"] = str(job_dir)
        return cached

    dl_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--retries",
        "5",
        "--fragment-retries",
        "5",
        "--fixup",
        "warn",
        *cookie_args,
        "-f",
        fmt,
        "--merge-output-format",
        "mp4",
        "-o",
        str(job_dir / "source.%(ext)s"),
        url,
    ]
    res = subprocess.run(dl_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed:\n{res.stderr.strip()}")

    # Fallback if yt-dlp produced another extension
    if not video_path.exists():
        candidates = sorted(job_dir.glob("source.*"))
        media = [p for p in candidates if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
        if not media:
            raise FileNotFoundError(f"Downloaded video file not found in {job_dir}")
        video_path = media[0]

    payload = {
        "id": info.get("id", video_id),
        "video_key": video_id,
        "title": info.get("title", "Untitled"),
        "uploader": info.get("uploader") or info.get("channel") or "Unknown",
        "webpage_url": info.get("webpage_url", url),
        "duration": float(info.get("duration") or 0.0),
        "extractor": info.get("extractor_key", "Unknown"),
        "video_path": str(video_path),
        "job_dir": str(job_dir),
    }
    with meta_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    return payload
