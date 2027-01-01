"""Hardware detection, resource safety checks, and adaptive profile selection."""

from __future__ import annotations

import http.client
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class GPUInfo:
    available: bool
    name: str
    total_vram_mb: int
    free_vram_mb: int
    driver_version: str


@dataclass(frozen=True)
class ResourceProfile:
    whisper_device: str
    whisper_compute_type: str
    whisper_model: str
    max_concurrent_heavy_models: int
    reason: str


def detect_gpu() -> GPUInfo:
    """Detect NVIDIA GPU and VRAM via nvidia-smi without importing torch."""
    if shutil.which("nvidia-smi") is None:
        return GPUInfo(False, "none", 0, 0, "none")
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return GPUInfo(False, "none", 0, 0, "none")
        line = res.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        return GPUInfo(
            available=True,
            name=parts[0],
            total_vram_mb=int(float(parts[1])),
            free_vram_mb=int(float(parts[2])),
            driver_version=parts[3] if len(parts) > 3 else "unknown",
        )
    except Exception:
        return GPUInfo(False, "none", 0, 0, "none")


def select_resource_profile(gpu: GPUInfo | None = None) -> ResourceProfile:
    """Select safe inference settings for RTX 2050 4 GB VRAM and CPU fallback."""
    info = gpu if gpu is not None else detect_gpu()
    if info.available and info.free_vram_mb >= 2500:
        return ResourceProfile(
            whisper_device="cuda",
            whisper_compute_type="int8_float16",
            whisper_model="small",
            max_concurrent_heavy_models=1,
            reason=f"GPU available ({info.name}, {info.free_vram_mb} MiB free); sequential 1-model policy enforced.",
        )
    return ResourceProfile(
        whisper_device="cpu",
        whisper_compute_type="int8",
        whisper_model="small",
        max_concurrent_heavy_models=1,
        reason="Insufficient free VRAM or no GPU detected; falling back to CPU int8.",
    )


def check_ollama(host: str = "127.0.0.1", port: int = 11434, timeout: float = 1.5) -> dict[str, Any]:
    conn: http.client.HTTPConnection | None = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request("GET", "/api/tags")
        resp = conn.getresponse()
        return {"running": resp.status == 200, "status_code": resp.status}
    except Exception as exc:
        return {"running": False, "error": type(exc).__name__}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def run_health_check(project_dir: str | Path, min_free_disk_gb: float = 5.0) -> dict[str, Any]:
    """Run deterministic environment health check."""
    root = Path(project_dir)
    gpu = detect_gpu()
    profile = select_resource_profile(gpu)
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    ffprobe_ok = shutil.which("ffprobe") is not None
    disk = shutil.disk_usage(str(root if root.exists() else Path.cwd()))
    free_gb = round(disk.free / (1024 ** 3), 2)
    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "cpu_count": os.cpu_count() or 1,
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": ffprobe_ok,
        "gpu": asdict(gpu),
        "resource_profile": asdict(profile),
        "disk_free_gb": free_gb,
        "disk_ok": free_gb >= min_free_disk_gb,
        "ollama": check_ollama(),
        "healthy": ffmpeg_ok and ffprobe_ok and free_gb >= min_free_disk_gb,
    }
