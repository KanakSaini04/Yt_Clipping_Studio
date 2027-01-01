"""Deterministic technical and campaign-compliance quality control gates (Section 6)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import Database
from .security import compute_sha256_file


def inspect_media(file_path: str | Path) -> dict[str, Any]:
    """Inspect a media file using FFprobe."""
    p = Path(file_path)
    if not p.exists():
        return {"ok": False, "error": f"File not found: {p}"}
    if shutil.which("ffprobe") is None:
        return {"ok": False, "error": "ffprobe not found on PATH"}

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(p),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    if res.returncode != 0:
        return {"ok": False, "error": res.stderr.strip() or "ffprobe failed"}

    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v_stream.get("width", 0)) if v_stream else 0
    height = int(v_stream.get("height", 0)) if v_stream else 0
    duration = float(fmt.get("duration") or (v_stream.get("duration") if v_stream else 0) or 0.0)
    aspect_ratio = (width / height) if (width > 0 and height > 0) else 0.0

    return {
        "ok": True,
        "path": str(p),
        "container": fmt.get("format_name", ""),
        "size_bytes": int(fmt.get("size", p.stat().st_size)),
        "duration_sec": round(duration, 3),
        "has_video": v_stream is not None,
        "video_codec": v_stream.get("codec_name", "") if v_stream else "",
        "width": width,
        "height": height,
        "aspect_ratio": round(aspect_ratio, 4),
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name", "") if a_stream else "",
        "audio_channels": int(a_stream.get("channels", 0)) if a_stream else 0,
    }


def check_full_decode_and_audio(file_path: str | Path) -> dict[str, Any]:
    """Verify file decodes cleanly end-to-end and inspect peak/mean volume."""
    if shutil.which("ffmpeg") is None:
        return {"ok": False, "error": "ffmpeg not found on PATH"}
    cmd = [
        "ffmpeg",
        "-v",
        "info",
        "-i",
        str(file_path),
        "-af",
        "volumedetect",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    stderr = res.stderr or ""
    mean_match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
    max_match = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
    return {
        "ok": res.returncode == 0,
        "decode_returncode": res.returncode,
        "mean_volume_db": float(mean_match.group(1)) if mean_match else None,
        "max_volume_db": float(max_match.group(1)) if max_match else None,
    }


def evaluate_clip_qc(
    *,
    file_path: str | Path,
    db: Database,
    campaign_id: str,
    min_duration_sec: float = 15.0,
    max_duration_sec: float = 60.0,
    require_vertical: bool = True,
    caption_text: str = "",
    tags: list[str] | None = None,
    required_tags: list[str] | None = None,
    required_disclosure: str = "",
    origin_workflow: str = "long_form_source",
    transforms_applied: list[str] | None = None,
    allowed_transformations: list[str] | None = None,
    check_decode: bool = True,
) -> dict[str, Any]:
    """Run deterministic technical + campaign compliance checks."""
    failures: list[str] = []
    warnings: list[str] = []
    tech: dict[str, Any] = {}
    comp: dict[str, Any] = {}

    media = inspect_media(file_path)
    tech["media"] = media
    if not media.get("ok"):
        failures.append(media.get("error", "Media inspection failed."))
        return {
            "passed": False,
            "technical_checks": tech,
            "compliance_checks": comp,
            "failures": failures,
            "warnings": warnings,
        }

    # Container & video checks
    if not media["has_video"]:
        failures.append("Missing video stream.")
    if "mp4" not in media["container"].lower():
        failures.append(f"Container is not MP4: {media['container']}")
    if require_vertical:
        ar = media["aspect_ratio"]
        target_ar = 9.0 / 16.0  # 0.5625
        if abs(ar - target_ar) > 0.03:
            failures.append(f"Aspect ratio {ar:.4f} is not 9:16 ({media['width']}x{media['height']}).")
        elif media["width"] < 720 or media["height"] < 1280:
            warnings.append(f"Vertical resolution below 720x1280: {media['width']}x{media['height']}.")

    # Duration bounds
    dur = media["duration_sec"]
    if dur < min_duration_sec or dur > max_duration_sec:
        failures.append(f"Duration {dur:.2f}s outside campaign range [{min_duration_sec}, {max_duration_sec}]s.")

    # Audio checks
    if not media["has_audio"]:
        failures.append("Missing audio stream.")
    elif check_decode:
        dec = check_full_decode_and_audio(file_path)
        tech["decode"] = dec
        if not dec["ok"]:
            failures.append("Full FFmpeg decode failed (corrupted stream).")
        if dec.get("mean_volume_db") is not None and dec["mean_volume_db"] < -50.0:
            failures.append(f"Audio appears nearly silent (mean {dec['mean_volume_db']} dB).")
        if dec.get("max_volume_db") is not None and dec["max_volume_db"] >= 0.0:
            warnings.append(f"Audio may be clipped (max {dec['max_volume_db']} dB).")

    # Output hash duplicate check
    output_hash = compute_sha256_file(file_path)
    tech["output_sha256"] = output_hash
    with db.connect() as conn:
        dup = conn.execute(
            "SELECT clip_id FROM clips WHERE campaign_id = ? AND output_sha256 = ?",
            (campaign_id, output_hash),
        ).fetchone()
    if dup:
        failures.append(f"Duplicate output hash already exists for campaign: {dup['clip_id']}")
    comp["duplicate_hash_found"] = dup is not None

    # Campaign permission expiry check
    with db.connect() as conn:
        camp = conn.execute(
            "SELECT permission_evidence, permission_expires_at_utc, ends_at_utc FROM campaigns WHERE campaign_id = ?",
            (campaign_id,),
        ).fetchone()
    if not camp:
        failures.append("Campaign record not found.")
    else:
        if not (camp["permission_evidence"] or "").strip():
            failures.append("Campaign lacks permission evidence.")
        now = datetime.now(timezone.utc)
        for col, label in [
            ("permission_expires_at_utc", "Permission"),
            ("ends_at_utc", "Campaign"),
        ]:
            ts = camp[col]
            if ts:
                norm = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
                dt = datetime.fromisoformat(norm)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt <= now:
                    failures.append(f"{label} expired at {ts}.")

    # Transformation permissions (Workflow A ready-made clip protection)
    applied = {t.lower() for t in (transforms_applied or [])}
    allowed = {t.lower() for t in (allowed_transformations or [])}
    if applied and origin_workflow == "ready_made_clips":
        disallowed = sorted(applied - allowed)
        if disallowed:
            failures.append(f"Disallowed transformations on ready-made clip: {', '.join(disallowed)}")
    comp["transforms_applied"] = sorted(applied)

    # Required tags & disclosure check
    present_tags = {t.lower().lstrip("#") for t in (tags or [])}
    missing_tags = [t for t in (required_tags or []) if t.lower().lstrip("#") not in present_tags]
    if missing_tags:
        failures.append(f"Missing required tags: {', '.join(missing_tags)}")
    if required_disclosure and required_disclosure.lower() not in (caption_text or "").lower():
        failures.append(f"Missing required disclosure: {required_disclosure}")

    comp["missing_tags"] = missing_tags
    comp["originality_and_monetization_risk"] = (
        "high" if origin_workflow == "ready_made_clips" else "medium"
    )

    return {
        "passed": len(failures) == 0,
        "output_sha256": output_hash,
        "technical_checks": tech,
        "compliance_checks": comp,
        "failures": failures,
        "warnings": warnings,
    }
