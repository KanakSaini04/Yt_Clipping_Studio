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
    enrichment: dict[str, Any] | None = None,
) -> Path:
    """Render a 1080x1920 30fps vertical Short with emotion FX, B-roll card, BGM, captions, and -14 LUFS."""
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

    en = enrichment or {}
    emotion_fx = str(en.get("emotion_fx") or "").strip()
    fx_chain = f"{emotion_fx}," if emotion_fx else ""

    broll_items = en.get("broll") or []
    broll_path: Path | None = None
    if broll_items:
        cand = Path(broll_items[0]["path"])
        if cand.exists():
            broll_path = cand
    broll_dur = min(max(1.5, float(en.get("broll_duration_sec", 3.5))), max(1.5, duration - 1.5))
    broll_start = min(3.2, max(1.0, duration * 0.15))
    broll_end = min(duration - 0.5, broll_start + broll_dur)

    bgm_path: Path | None = None
    if en.get("bgm_path"):
        bp = Path(en["bgm_path"])
        if bp.exists():
            bgm_path = bp
    bgm_vol = float(en.get("bgm_volume", 0.10))

    # Build base 9:16 video stream
    if strategy in ("face_crop", "center_crop"):
        cx = int(crop_plan["crop_x"])
        cw = int(crop_plan["crop_w"])
        ch = int(crop_plan["crop_h"])
        filter_parts = [
            f"[0:v]crop={cw}:{ch}:{cx}:0,"
            f"scale={out_w}:{out_h}:flags=lanczos,"
            f"fps={fps},{fx_chain}setsar=1[vbase]"
        ]
    elif strategy == "scale_fill":
        filter_parts = [
            f"[0:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},fps={fps},{fx_chain}setsar=1[vbase]"
        ]
    else:
        filter_parts = [
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},boxblur=24:4,eq=brightness=-0.12[bg2];"
            f"[fg]scale={out_w}:-2:flags=lanczos[fg2];"
            f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,fps={fps},{fx_chain}setsar=1[vbase]"
        ]

    inputs = [
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
    ]
    next_idx = 1

    # Optional B-roll / incident image overlay card in upper safe area
    vlabel = "vbase"
    if broll_path is not None:
        inputs.extend(["-loop", "1", "-t", f"{duration:.3f}", "-i", str(broll_path)])
        b_idx = next_idx
        next_idx += 1
        fade_out_st = max(broll_start + 0.4, broll_end - 0.35)
        filter_parts.append(
            f"[{b_idx}:v]scale=520:320:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"format=rgba,"
            f"pad=iw+12:ih+12:6:6:color=white@0.92,"
            f"fade=t=in:st={broll_start:.2f}:d=0.35:alpha=1,"
            f"fade=t=out:st={fade_out_st:.2f}:d=0.35:alpha=1[bcard];"
            f"[{vlabel}][bcard]overlay=(W-w)/2:260:enable='between(t,{broll_start:.2f},{broll_end:.2f})'[vwithcard]"
        )
        vlabel = "vwithcard"

    filter_parts.append(f"[{vlabel}]ass='{escaped_ass}'[vout]")

    # Audio chain: voice + optional softly ducked emotion BGM
    map_audio = ["0:a?"]
    audio_args: list[str] = []
    if bgm_path is not None:
        inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        m_idx = next_idx
        next_idx += 1
        fade_out_audio = max(0.5, duration - 1.2)
        filter_parts.append(
            f"[{m_idx}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
            f"volume={bgm_vol:.3f},"
            f"afade=t=in:st=0:d=0.6,"
            f"afade=t=out:st={fade_out_audio:.2f}:d=1.2[bgm];"
            f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2,"
            f"loudnorm=I={lufs}:TP={tp}:LRA={lra}[aout]"
        )
        map_audio = ["[aout]"]
    else:
        audio_args = ["-af", f"loudnorm=I={lufs}:TP={tp}:LRA={lra}"]

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        *map_audio,
        *audio_args,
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
