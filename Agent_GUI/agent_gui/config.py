"""Configuration and directory helpers for Agent_GUI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = path or CONFIG_PATH
    with cfg_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_path(rel_or_abs: str | Path) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else PROJECT_ROOT / p


def enable_dpi_awareness() -> bool:
    """Declare process per-monitor DPI awareness so mss pixels match pyautogui coordinates."""
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
            return True
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
            return True
    except Exception:
        return False


def ensure_runtime_dirs(cfg: dict[str, Any]) -> None:
    log_path = resolve_path(cfg.get("safety", {}).get("log_file", "logs/actions.jsonl"))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cap_dir = resolve_path(cfg.get("eyes", {}).get("capture_dir", "work/captures"))
    cap_dir.mkdir(parents=True, exist_ok=True)
    queue_dir = resolve_path(cfg.get("bridge", {}).get("queue_dir", "work/queue"))
    (queue_dir / "inbox").mkdir(parents=True, exist_ok=True)
    (queue_dir / "outbox").mkdir(parents=True, exist_ok=True)
    media_dir = resolve_path(cfg.get("media", {}).get("output_dir", "work/media"))
    media_dir.mkdir(parents=True, exist_ok=True)
