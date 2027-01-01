"""Terminal module: guarded PowerShell and CMD execution plus opening visible terminal windows."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

from .safety import SafetyGuard

MAX_OUTPUT_CHARS = 16000


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


class TerminalTool:
    """Gives an AI agent guarded PowerShell and CMD capabilities."""

    def __init__(self, safety: SafetyGuard) -> None:
        self.safety = safety

    def _validate_cwd(self, cwd: str | None) -> tuple[str | None, str | None]:
        if not cwd:
            return None, None
        p = Path(cwd).expanduser().resolve()
        if not p.exists() or not p.is_dir():
            return None, f"Working directory not found: {cwd}"
        return str(p), None

    def run_command(
        self,
        command: str,
        shell: str = "powershell",
        cwd: str | None = None,
        timeout: int = 30,
    ) -> dict[str, Any]:
        """Run a command in PowerShell or CMD, gated by SafetyGuard."""
        cmd_text = (command or "").strip()
        sh = (shell or "powershell").strip().lower()
        if sh not in ("powershell", "ps", "cmd"):
            return {"executed": False, "status": "error", "error": f"Unsupported shell: {shell}. Use 'powershell' or 'cmd'."}
        if not cmd_text:
            return {"executed": False, "status": "error", "error": "Command cannot be empty."}

        norm_shell = "cmd" if sh == "cmd" else "powershell"
        safe_cwd, cwd_err = self._validate_cwd(cwd)
        if cwd_err:
            return {"executed": False, "status": "error", "error": cwd_err}

        timeout_sec = max(1, min(int(timeout), 300))
        params = {
            "command": cmd_text,
            "shell": norm_shell,
            "cwd": safe_cwd,
            "timeout": timeout_sec,
        }
        allowed, status = self.safety.check_allowed("terminal_run", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}

        if norm_shell == "powershell":
            wrapped = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + cmd_text
            args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", wrapped]
        else:
            args = ["cmd.exe", "/c", cmd_text]

        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                args,
                cwd=safe_cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            result = {
                "shell": norm_shell,
                "cwd": safe_cwd,
                "exit_code": proc.returncode,
                "stdout": _clip(proc.stdout or ""),
                "stderr": _clip(proc.stderr or ""),
                "timed_out": False,
                "duration_ms": elapsed_ms,
            }
            entry_status = "ok" if proc.returncode == 0 else "nonzero_exit"
            self.safety.log_action("terminal_run", params, executed=True, status=entry_status, result={"exit_code": proc.returncode, "duration_ms": elapsed_ms})
            return {"executed": True, "status": entry_status, **result}
        except subprocess.TimeoutExpired as exc:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            self.safety.log_action("terminal_run", params, executed=True, status="timeout", result={"duration_ms": elapsed_ms})
            return {
                "executed": True,
                "status": "timeout",
                "shell": norm_shell,
                "cwd": safe_cwd,
                "exit_code": None,
                "stdout": _clip(out),
                "stderr": _clip(err),
                "timed_out": True,
                "duration_ms": elapsed_ms,
            }
        except Exception as exc:
            self.safety.log_action("terminal_run", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}

    def open_terminal(
        self,
        shell: str = "powershell",
        cwd: str | None = None,
        command: str | None = None,
    ) -> dict[str, Any]:
        """Open a visible interactive PowerShell or CMD window on the desktop."""
        sh = (shell or "powershell").strip().lower()
        if sh not in ("powershell", "ps", "cmd"):
            return {"executed": False, "status": "error", "error": f"Unsupported shell: {shell}. Use 'powershell' or 'cmd'."}

        norm_shell = "cmd" if sh == "cmd" else "powershell"
        safe_cwd, cwd_err = self._validate_cwd(cwd)
        if cwd_err:
            return {"executed": False, "status": "error", "error": cwd_err}

        cmd_text = (command or "").strip() or None
        params = {"shell": norm_shell, "cwd": safe_cwd, "command": cmd_text}
        allowed, status = self.safety.check_allowed("terminal_open", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}

        if norm_shell == "powershell":
            args = ["powershell", "-NoExit"]
            if cmd_text:
                args += ["-Command", cmd_text]
        else:
            args = ["cmd.exe"]
            if cmd_text:
                args += ["/k", cmd_text]

        try:
            creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            proc = subprocess.Popen(args, cwd=safe_cwd, creationflags=creationflags)
            self.safety.log_action("terminal_open", params, executed=True, status="ok", result={"pid": proc.pid})
            return {"executed": True, "status": "ok", "shell": norm_shell, "cwd": safe_cwd, "pid": proc.pid}
        except Exception as exc:
            self.safety.log_action("terminal_open", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}
