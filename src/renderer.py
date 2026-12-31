"""FFmpeg vertical 9:16 renderer with smart crop, hook banner, karaoke captions, and -14 LUFS loudness."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any


def _ff_escape_path(path: Path) -> str:
    """Escape a Windows path for FFmpeg filter arguments (ass=...)."""
    s = str(path.resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def render_clip(
    source_video: Path,
    clip: dict[str, Any],
    crop_plan: dict[str, Any],
    ass_path: Path,
    out_mp4: Path,
    cfg: dict[str, Any],
) -> Path:
    """Render a 1080x1920 30fps vertical Short with captions and normalized audio."""
    res_cfg = cfg.get("output_resolution", {})
    out_w = int(res_cfg.get("width", 1080))
    out_h = int(res_cfg.get("height", 1920))
    fps = int(res_cfg.get("fps", 30))

    audio_cfg = cfg.get("audio", {})
    lufs = float(audio_cfg.get("loudness_target_lufs", -14.0))
    tp = float(audio_cfg.get("true_peak_db", -1.5))
    lra = float(audio_cfg.get("loudness_range", 11.0))

    start = float(clip["start"])
    duration = float(clip["end"]) - start
    strategy = crop_plan.get("strategy", "blur_bg")
    escaped_ass = _ff_escape_path(ass_path)

    if strategy in ("face_crop", "center_crop"):
        cx = int(crop_plan["crop_x"])
        cw = int(crop_plan["crop_w"])
        ch = int(crop_plan["crop_h"])
        vfilter = (
            f"[0:v]crop={cw}:{ch}:{cx}:0,"
            f"scale={out_w}:{out_h}:flags=lanczos,"
            f"fps={fps},"
            f"ass='{escaped_ass}'[vout]"
        )
    elif strategy == "scale_fill":
        vfilter = (
            f"[0:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},"
            f"fps={fps},"
            f"ass='{escaped_ass}'[vout]"
        )
    else:
        # Clean blurred background fill for wide/gaming/multi-speaker frames
        vfilter = (
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},boxblur=24:4,eq=brightness=-0.12[bg2];"
            f"[fg]scale={out_w}:-2:flags=lanczos[fg2];"
            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,"
            f"fps={fps},"
            f"ass='{escaped_ass}'[vout]"
        )

    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
        "-filter_complex",
        vfilter,
        "-map",
        "[vout]",
        "-map",
        "0:a?",
        "-af",
        f"loudnorm=I={lufs}:TP={tp}:LRA={lra}",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg render failed for {out_mp4.name}:\n{res.stderr.strip()}")
    return out_mp4
