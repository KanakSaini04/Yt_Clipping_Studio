"""Safety guard: dry-run mode, kill-switch hotkey, bounds validation, and JSONL action log."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import resolve_path


class SafetyGuard:
    """Central gatekeeper every Hand action must pass through before executing."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        s_cfg = cfg.get("safety", {})
        self.dry_run: bool = bool(s_cfg.get("dry_run", True))
        self.failsafe_enabled: bool = bool(s_cfg.get("pyautogui_failsafe", True))
        self.kill_switch_hotkey: str = str(s_cfg.get("kill_switch_hotkey", "f12")).lower()
        self.action_pause_sec: float = float(s_cfg.get("action_pause_sec", 0.15))
        self.log_path: Path = resolve_path(s_cfg.get("log_file", "logs/actions.jsonl"))
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._killed: bool = False
        self._lock = threading.Lock()
        self._listener_started: bool = False

    def is_killed(self) -> bool:
        with self._lock:
            return self._killed

    def trigger_kill(self, reason: str = "manual") -> dict[str, Any]:
        with self._lock:
            self._killed = True
        return self.log_action("safety_kill", {"reason": reason}, executed=False, status="killed")

    def reset_kill(self) -> dict[str, Any]:
        with self._lock:
            self._killed = False
        return self.log_action("safety_reset", {}, executed=False, status="reset")

    def set_dry_run(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.dry_run = bool(enabled)
        return self.log_action("set_dry_run", {"dry_run": self.dry_run}, executed=False, status="ok")

    def start_kill_switch_listener(self) -> bool:
        """Start background keyboard listener for the emergency stop key (e.g., F12)."""
        if self._listener_started:
            return True
        try:
            from pynput import keyboard

            target_name = self.kill_switch_hotkey.strip().lower()

            def _on_press(key: Any) -> None:
                key_name = getattr(key, "name", None)
                if key_name and key_name.lower() == target_name:
                    self.trigger_kill(reason=f"hotkey:{target_name}")

            listener = keyboard.Listener(on_press=_on_press, daemon=True)
            listener.start()
            self._listener_started = True
            return True
        except Exception:
            return False

    def check_allowed(self, action: str, params: dict[str, Any]) -> tuple[bool, str]:
        """Return (allowed, status). Raises no exceptions for dry-run or kill-switch."""
        if self.is_killed():
            self.log_action(action, params, executed=False, status="blocked_killed")
            return False, "blocked_killed"
        if self.dry_run:
            self.log_action(action, params, executed=False, status="dry_run")
            return False, "dry_run"
        return True, "execute"

    def log_action(
        self,
        action: str,
        params: dict[str, Any],
        executed: bool,
        status: str,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "params": params,
            "executed": executed,
            "status": status,
            "result": result or {},
        }
        with self._lock:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def read_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        recent = lines[-max(1, min(limit, 500)):]
        out: list[dict[str, Any]] = []
        for line in recent:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        return out

    def status(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "killed": self.is_killed(),
            "kill_switch_hotkey": self.kill_switch_hotkey,
            "failsafe_enabled": self.failsafe_enabled,
            "listener_active": self._listener_started,
            "log_file": str(self.log_path),
        }
