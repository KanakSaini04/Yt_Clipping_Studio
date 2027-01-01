"""Media module: local video/audio metadata, keyframe extraction, and audio peak stats via ffmpeg/ffprobe."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import resolve_path


def _parse_fps(rate: str | None) -> float | None:
    if not rate or rate == "0/0":
        return None
    if "/" in rate:
        num, den = rate.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d else None
        except Exception:
            return None
    try:
        return round(float(rate), 3)
    except Exception:
        return None


class MediaTool:
    """Gives an AI agent local awareness of video and audio files using ffmpeg/ffprobe."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        m_cfg = cfg.get("media", {})
        self.output_dir: Path = resolve_path(m_cfg.get("output_dir", "work/media"))
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _require_bin(self, name: str) -> tuple[str | None, str | None]:
        path = shutil.which(name)
        if not path:
            return None, f"{name} is not installed or not in PATH."
        return path, None

    def _validate_file(self, file_path: str) -> tuple[Path | None, str | None]:
        if not (file_path or "").strip():
            return None, "file_path cannot be empty."
        p = Path(file_path).expanduser().resolve()
        if not p.exists() or not p.is_file():
            return None, f"Media file not found: {file_path}"
        return p, None

    def get_info(self, file_path: str) -> dict[str, Any]:
        """Inspect video/audio metadata (duration, resolution, FPS, codecs, channels) via ffprobe."""
        p, err = self._validate_file(file_path)
        if err or p is None:
            return {"ok": False, "error": err}
        ffprobe, err = self._require_bin("ffprobe")
        if err or ffprobe is None:
            return {"ok": False, "error": err}

        cmd = [
            ffprobe,
            "-v", "error",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(p),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            if proc.returncode != 0:
                return {"ok": False, "error": (proc.stderr or proc.stdout or f"ffprobe exit {proc.returncode}").strip()}
            data = json.loads(proc.stdout)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        fmt = data.get("format", {}) or {}
        streams = data.get("streams", []) or []
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        duration = None
        if fmt.get("duration") is not None:
            try:
                duration = round(float(fmt["duration"]), 3)
            except Exception:
                duration = None

        size_bytes = None
        if fmt.get("size") is not None:
            try:
                size_bytes = int(fmt["size"])
            except Exception:
                size_bytes = None

        return {
            "ok": True,
            "path": str(p),
            "format": fmt.get("format_name"),
            "duration_sec": duration,
            "size_bytes": size_bytes,
            "video": (
                {
                    "codec": video_stream.get("codec_name"),
                    "width": video_stream.get("width"),
                    "height": video_stream.get("height"),
                    "fps": _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")),
                }
                if video_stream
                else None
            ),
            "audio": (
                {
                    "codec": audio_stream.get("codec_name"),
                    "sample_rate": int(audio_stream["sample_rate"]) if str(audio_stream.get("sample_rate", "")).isdigit() else None,
                    "channels": audio_stream.get("channels"),
                }
                if audio_stream
                else None
            ),
        }

    def extract_frames(
        self,
        file_path: str,
        interval_sec: float = 2.0,
        max_frames: int = 8,
        max_width: int = 1280,
    ) -> dict[str, Any]:
        """Extract keyframe PNG images from a video at regular intervals using ffmpeg."""
        p, err = self._validate_file(file_path)
        if err or p is None:
            return {"ok": False, "frames": [], "error": err}
        ffmpeg, err = self._require_bin("ffmpeg")
        if err or ffmpeg is None:
            return {"ok": False, "frames": [], "error": err}

        step = max(0.25, float(interval_sec))
        limit = max(1, min(int(max_frames), 30))
        width = max(160, min(int(max_width), 3840))
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        run_dir = self.output_dir / f"frames_{stamp}"
        run_dir.mkdir(parents=True, exist_ok=True)

        pattern = str(run_dir / "frame_%03d.png")
        vf = f"fps=1/{step},scale='min({width},iw)':-1"
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-i", str(p),
            "-vf", vf,
            "-frames:v", str(limit),
            pattern,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            if proc.returncode != 0:
                return {"ok": False, "frames": [], "error": (proc.stderr or proc.stdout or f"ffmpeg exit {proc.returncode}").strip()}
        except Exception as exc:
            return {"ok": False, "frames": [], "error": str(exc)}

        frames = sorted(str(f) for f in run_dir.glob("frame_*.png"))
        return {
            "ok": True,
            "path": str(p),
            "output_dir": str(run_dir),
            "interval_sec": step,
            "count": len(frames),
            "frames": frames,
        }

    def audio_stats(self, file_path: str) -> dict[str, Any]:
        """Compute audio peak and mean volume (dB) using ffmpeg volumedetect."""
        p, err = self._validate_file(file_path)
        if err or p is None:
            return {"ok": False, "error": err}
        ffmpeg, err = self._require_bin("ffmpeg")
        if err or ffmpeg is None:
            return {"ok": False, "error": err}

        cmd = [
            ffmpeg,
            "-hide_banner",
            "-i", str(p),
            "-af", "volumedetect",
            "-vn",
            "-f", "null",
            "-",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            # ffmpeg prints volumedetect summary to stderr
            log = (proc.stderr or "") + "\n" + (proc.stdout or "")
            if proc.returncode != 0:
                return {"ok": False, "error": log.strip()[-800:] or f"ffmpeg exit {proc.returncode}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        mean_m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
        max_m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
        samples_m = re.search(r"n_samples:\s*(\d+)", log)

        return {
            "ok": True,
            "path": str(p),
            "mean_volume_db": float(mean_m.group(1)) if mean_m else None,
            "max_volume_db": float(max_m.group(1)) if max_m else None,
            "n_samples": int(samples_m.group(1)) if samples_m else None,
        }
