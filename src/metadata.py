"""YouTube Shorts metadata bundle generator (thumbnail, title, description, tags, pinned comment)."""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path
from typing import Any

import cv2
from PIL import Image, ImageDraw, ImageFont


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\ariblk.ttf",   # Arial Black
        r"C:\Windows\Fonts\impact.ttf",   # Impact
        r"C:\Windows\Fonts\arialbd.ttf",  # Arial Bold
        r"C:\Windows\Fonts\segoeuib.ttf", # Segoe UI Bold
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_thumbnail(
    clip_mp4: Path,
    hook_title: str,
    out_png: Path,
) -> Path:
    """Grab a sharp frame ~1.2s in and overlay bold high-contrast thumbnail text."""
    cap = cv2.VideoCapture(str(clip_mp4))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(fps * 1.2))
    ok, frame = cap.read()
    if not ok or frame is None:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = cap.read()
    cap.release()

    if not ok or frame is None:
        img = Image.new("RGB", (1080, 1920), color=(16, 16, 20))
    else:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb).resize((1080, 1920))

    draw = ImageDraw.Draw(img, "RGBA")
    # Dark top & bottom vignette for crisp text readability
    draw.rectangle([(0, 0), (1080, 460)], fill=(0, 0, 0, 150))
    draw.rectangle([(0, 1480), (1080, 1920)], fill=(0, 0, 0, 175))

    font = _load_bold_font(88)
    wrapped = textwrap.wrap(hook_title.upper().strip(), width=15)[:3]
    y = 140
    for line in wrapped:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (1080 - tw) // 2
        draw.text((x + 5, y + 5), line, font=font, fill=(0, 0, 0, 235))
        draw.text((x, y), line, font=font, fill=(255, 230, 0, 255))
        y += 108

    img.save(out_png, format="PNG")
    return out_png


def _build_tags(source_meta: dict[str, Any], clip: dict[str, Any], cfg: dict[str, Any]) -> list[str]:
    base = [t.lstrip("#").lower() for t in cfg.get("defaults", {}).get("hashtags", [])]
    extra_raw = re.findall(r"[a-zA-Z0-9]{4,}", f"{source_meta.get('title', '')} {clip.get('hook_title', '')}")
    stop = {"this", "that", "with", "from", "have", "what", "when", "your", "will", "just", "about", "wait"}
    extras = [w.lower() for w in extra_raw if w.lower() not in stop]
    seen: set[str] = set()
    tags: list[str] = []
    for t in base + extras + [source_meta.get("uploader", "").lower().replace(" ", "")]:
        if t and t not in seen:
            seen.add(t)
            tags.append(t)
        if len(tags) >= 15:
            break
    return tags


def generate_metadata_bundle(
    clip: dict[str, Any],
    clip_index: int,
    source_meta: dict[str, Any],
    out_dir: Path,
    clip_mp4: Path,
    srt_path: Path,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Generate thumbnail.png, metadata.json, and copy-ready upload_kit.md."""
    hook = str(clip.get("hook_title", "WAIT FOR THIS")).strip()
    title_case_hook = hook.title().rstrip(".")
    title = f"{title_case_hook} #shorts"
    if len(title) > 95:
        title = title[:87].rstrip() + " #shorts"

    hashtags = " ".join(cfg.get("defaults", {}).get("hashtags", ["#shorts", "#viral", "#clips"]))
    uploader = source_meta.get("uploader", "Creator")
    src_url = source_meta.get("webpage_url", "")
    description = (
        f"{hook.capitalize()} — watch until the end.\n\n"
        f"Source clip from: {uploader} ({src_url})\n"
        f"Clip timestamp: {clip['start']:.1f}s – {clip['end']:.1f}s ({clip['duration']:.1f}s)\n\n"
        f"{hashtags}"
    )
    tags = _build_tags(source_meta, clip, cfg)
    pinned_comment = "Agree or disagree? Drop your take below 👇"

    thumb_path = generate_thumbnail(clip_mp4, hook, out_dir / "thumbnail.png")

    meta = {
        "clip_index": clip_index,
        "title": title,
        "hook_title": hook,
        "viral_score": clip.get("score", 0.0),
        "reasons": clip.get("reasons", []),
        "start_sec": clip["start"],
        "end_sec": clip["end"],
        "duration_sec": clip["duration"],
        "description": description,
        "tags": tags,
        "pinned_comment": pinned_comment,
        "files": {
            "video": clip_mp4.name,
            "thumbnail": thumb_path.name,
            "subtitles_srt": srt_path.name,
        },
        "source": {
            "title": source_meta.get("title"),
            "uploader": uploader,
            "url": src_url,
        },
        "transcript_excerpt": clip.get("text", "")[:500],
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    upload_kit = f"""# Clip {clip_index:02d} Upload Kit

- **Viral Score:** {clip.get('score', 0.0)} / 100
- **Timestamp:** {clip['start']:.1f}s – {clip['end']:.1f}s ({clip['duration']:.1f}s)
- **Why selected:** {', '.join(clip.get('reasons', [])) or 'Top retention score'}

## Title
{title}

## Description
{description}

## Tags
{', '.join(tags)}

## Pinned Comment
{pinned_comment}

## Files
- Video: `{clip_mp4.name}`
- Thumbnail: `{thumb_path.name}`
- Subtitles: `{srt_path.name}`
"""
    (out_dir / "upload_kit.md").write_text(upload_kit, encoding="utf-8")
    return meta
