"""Macro storage and replay engine for Agent_GUI (zero-dependency JSON workflows).

Saves reusable sequences of Agent_GUI File-Queue actions under `work/macros/<name>.json`
and replays them sequentially through the active bridge dispatcher while obeying SafetyGuard
(`dry_run`, `F12` kill switch, and JSONL logging) on every step.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from .safety import SafetyGuard

_SAFE_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class MacroStore:
    """Stores, lists, deletes, and replays named JSON action macros."""

    def __init__(self, cfg: dict[str, Any], safety: SafetyGuard) -> None:
        m_cfg = cfg.get("macros", {})
        self.macros_dir = Path(m_cfg.get("dir", "work/macros")).resolve()
        self.macros_dir.mkdir(parents=True, exist_ok=True)
        self.safety = safety

    def _resolve(self, name: str) -> tuple[str | None, Path | None, str | None]:
        clean = (name or "").strip()
        if not _SAFE_NAME.match(clean):
            return None, None, "Macro name must be 1-64 chars (letters, digits, _, -)."
        return clean, (self.macros_dir / f"{clean}.json").resolve(), None

    def save(self, name: str, steps: list[dict[str, Any]], description: str = "") -> dict[str, Any]:
        """Save a named list of {action, params} steps."""
        clean, path, err = self._resolve(name)
        if err or path is None:
            return {"executed": False, "status": "error", "error": err}
        if not isinstance(steps, list) or not steps:
            return {"executed": False, "status": "error", "error": "steps must be a non-empty list."}
        normalized = []
        for i, step in enumerate(steps):
            if not isinstance(step, dict) or not str(step.get("action", "")).strip():
                return {"executed": False, "status": "error", "error": f"Step {i} missing 'action'."}
            act = str(step["action"]).strip()
            if act == "macro.replay":
                return {"executed": False, "status": "error", "error": "Recursive macro.replay is not allowed."}
            normalized.append({"action": act, "params": dict(step.get("params") or {})})

        params = {"name": clean, "steps": len(normalized)}
        allowed, status = self.safety.check_allowed("macro_save", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}

        payload = {"name": clean, "description": (description or "").strip(), "steps": normalized}
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        self.safety.log_action("macro_save", params, executed=True, status="ok", result={"path": str(path)})
        return {"executed": True, "status": "ok", "name": clean, "steps": len(normalized), "path": str(path)}

    def list_macros(self) -> dict[str, Any]:
        """List all saved macros."""
        items: list[dict[str, Any]] = []
        for fp in sorted(self.macros_dir.glob("*.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                items.append({
                    "name": data.get("name", fp.stem),
                    "description": data.get("description", ""),
                    "steps": len(data.get("steps") or []),
                    "path": str(fp),
                })
            except Exception:
                continue
        return {"ok": True, "count": len(items), "macros": items}

    def get(self, name: str) -> dict[str, Any]:
        """Read a saved macro definition."""
        clean, path, err = self._resolve(name)
        if err or path is None:
            return {"ok": False, "error": err}
        if not path.is_file():
            return {"ok": False, "error": f"Macro not found: {clean}"}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {"ok": True, **data, "path": str(path)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete(self, name: str) -> dict[str, Any]:
        """Delete a saved macro file (gated by SafetyGuard)."""
        clean, path, err = self._resolve(name)
        if err or path is None:
            return {"executed": False, "status": "error", "error": err}
        if not path.is_file():
            return {"executed": False, "status": "not_found", "error": f"Macro not found: {clean}"}
        params = {"name": clean}
        allowed, status = self.safety.check_allowed("macro_delete", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        path.unlink(missing_ok=True)
        self.safety.log_action("macro_delete", params, executed=True, status="ok")
        return {"executed": True, "status": "ok", "name": clean}

    def replay(
        self,
        name: str,
        dispatch_fn: Callable[[str, dict[str, Any]], Any],
        stop_on_error: bool = True,
    ) -> dict[str, Any]:
        """Replay each step of a saved macro sequentially using dispatch_fn."""
        data = self.get(name)
        if not data.get("ok"):
            return {"ok": False, "error": data.get("error", "Macro not found.")}
        steps = data.get("steps") or []
        results: list[dict[str, Any]] = []
        for idx, step in enumerate(steps):
            if self.safety.status().get("killed"):
                results.append({"step": idx, "action": step["action"], "ok": False, "error": "Kill switch active."})
                return {"ok": False, "name": data["name"], "completed": idx, "total": len(steps), "results": results, "stopped": "killed"}
            act = str(step.get("action", "")).strip()
            sparams = dict(step.get("params") or {})
            try:
                out = dispatch_fn(act, sparams)
                step_ok = True
                if isinstance(out, dict):
                    if out.get("ok") is False or out.get("status") in ("error", "blocked_killed", "invalid_args", "timeout"):
                        step_ok = False
                results.append({"step": idx, "action": act, "ok": step_ok, "result": out})
                if not step_ok and stop_on_error:
                    return {"ok": False, "name": data["name"], "completed": idx + 1, "total": len(steps), "results": results, "stopped": "error"}
            except Exception as exc:
                results.append({"step": idx, "action": act, "ok": False, "error": str(exc)})
                if stop_on_error:
                    return {"ok": False, "name": data["name"], "completed": idx + 1, "total": len(steps), "results": results, "stopped": "exception"}
        return {"ok": True, "name": data["name"], "completed": len(results), "total": len(steps), "results": results}
