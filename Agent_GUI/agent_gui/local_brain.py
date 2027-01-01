"""Local offline AI brain for Agent_GUI using Ollama (zero cloud tokens).

Connects to a locally running Ollama server (default 127.0.0.1:11434) using stdlib only
so small models (e.g., qwen2.5:3b, qwen2.5:1.5b, moondream) can read OCR lines, pick click
targets, and summarize screen/log text completely offline.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import time
import urllib.request
from typing import Any


def ensure_ollama_running(host: str = "127.0.0.1", port: int = 11434, wait_sec: float = 4.0) -> dict[str, Any]:
    """Start `ollama serve` silently in the background if the local port is not yet listening."""
    def _is_up() -> bool:
        try:
            with socket.create_connection((host, int(port)), timeout=0.4):
                return True
        except OSError:
            return False

    if _is_up():
        return {"ok": True, "already_running": True, "started": False}

    exe = shutil.which("ollama")
    if not exe:
        return {"ok": False, "already_running": False, "started": False, "error": "ollama executable not found on PATH."}

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        proc = subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except Exception as exc:
        return {"ok": False, "already_running": False, "started": False, "error": str(exc)}

    deadline = time.time() + max(0.5, float(wait_sec))
    while time.time() < deadline:
        if _is_up():
            return {"ok": True, "already_running": False, "started": True, "pid": proc.pid}
        time.sleep(0.25)
    return {"ok": False, "already_running": False, "started": True, "pid": proc.pid, "error": "Ollama started but port not ready yet."}


class LocalBrain:
    """Zero-dependency client for a local Ollama instance."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        o_cfg = cfg.get("ollama", {})
        self.host: str = str(o_cfg.get("host", "127.0.0.1"))
        self.port: int = int(o_cfg.get("port", 11434))
        self.default_model: str = str(o_cfg.get("model", "qwen2.5:3b"))
        self.timeout_sec: float = float(o_cfg.get("timeout_sec", 45.0))

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _get_json(self, path: str) -> Any:
        req = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def _post_json(self, path: str, payload: dict[str, Any]) -> Any:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def status(self) -> dict[str, Any]:
        """Check whether Ollama is running locally and list installed models."""
        try:
            data = self._get_json("/api/tags")
            models = [m.get("name") for m in (data.get("models") or []) if m.get("name")]
            selected = self.default_model if self.default_model in models else (models[0] if models else self.default_model)
            return {
                "ok": True,
                "connected": True,
                "endpoint": self.base_url,
                "default_model": self.default_model,
                "selected_model": selected,
                "models": models,
            }
        except Exception as exc:
            return {
                "ok": False,
                "connected": False,
                "endpoint": self.base_url,
                "error": str(exc),
                "hint": "Start Ollama (run `ollama serve` or open the Ollama app) and pull a small model like `ollama pull qwen2.5:3b`.",
            }

    def ask(
        self,
        prompt: str,
        system: str | None = None,
        model: str | None = None,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        """Send a prompt to the local Ollama model and return its response."""
        text = (prompt or "").strip()
        if not text:
            return {"ok": False, "error": "Prompt cannot be empty."}
        chosen = (model or "").strip()
        if not chosen:
            st = self.status()
            if not st.get("connected"):
                return {"ok": False, "error": st.get("error"), "hint": st.get("hint")}
            chosen = st["selected_model"]

        payload: dict[str, Any] = {
            "model": chosen,
            "prompt": text,
            "stream": False,
        }
        if system:
            payload["system"] = system
        if json_mode:
            payload["format"] = "json"
        try:
            res = self._post_json("/api/generate", payload)
            return {
                "ok": True,
                "model": chosen,
                "response": str(res.get("response", "")).strip(),
                "total_duration_ms": round(float(res.get("total_duration", 0)) / 1e6, 1),
            }
        except Exception as exc:
            return {"ok": False, "model": chosen, "error": str(exc)}

    def choose_ocr_target(
        self,
        goal: str,
        ocr_lines: list[dict[str, Any]],
        model: str | None = None,
        max_lines: int = 80,
    ) -> dict[str, Any]:
        """Use the local Ollama model to choose the best OCR line matching goal."""
        compact = []
        for idx, ln in enumerate((ocr_lines or [])[:max_lines]):
            t = str(ln.get("text", "")).strip()
            if not t:
                continue
            compact.append(f"{idx}: ({ln.get('center_x')},{ln.get('center_y')}) {t[:90]}")
        if not compact:
            return {"ok": False, "error": "No OCR lines provided."}

        system = (
            "You pick the single best UI element from OCR lines for the user's goal. "
            "Respond ONLY with JSON: {\"index\": <int>, \"reason\": \"<short reason>\"}."
        )
        prompt = f"Goal: {goal}\n\nOCR lines:\n" + "\n".join(compact)
        res = self.ask(prompt, system=system, model=model, json_mode=True)
        if not res.get("ok"):
            return res
        try:
            parsed = json.loads(res["response"])
            idx = int(parsed.get("index", -1))
            if idx < 0 or idx >= len(ocr_lines):
                return {"ok": False, "error": f"Model returned invalid index: {idx}", "raw": res["response"]}
            target = ocr_lines[idx]
            return {
                "ok": True,
                "model": res["model"],
                "index": idx,
                "reason": str(parsed.get("reason", "")),
                "target": target,
                "duration_ms": res.get("total_duration_ms"),
            }
        except Exception as exc:
            return {"ok": False, "error": f"Failed to parse model JSON: {exc}", "raw": res.get("response")}

    def look(
        self,
        prompt: str,
        image_path: str,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Analyze an image offline using a local Ollama vision model (e.g., qwen2.5vl:3b)."""
        import base64
        from pathlib import Path

        text = (prompt or "").strip() or "Describe what you see on this screen concisely."
        img_file = Path(image_path).expanduser().resolve()
        if not img_file.is_file():
            return {"ok": False, "error": f"Image not found: {image_path}"}

        chosen = (model or "").strip()
        if not chosen:
            st = self.status()
            if not st.get("connected"):
                return {"ok": False, "error": st.get("error"), "hint": st.get("hint")}
            models = st.get("models") or []
            vision_hits = [m for m in models if any(tag in m.lower() for tag in ("vl", "vision", "llava", "moondream", "gemma3"))]
            chosen = vision_hits[0] if vision_hits else st["selected_model"]

        try:
            encoded = base64.b64encode(img_file.read_bytes()).decode("ascii")
            payload: dict[str, Any] = {
                "model": chosen,
                "prompt": text,
                "images": [encoded],
                "stream": False,
            }
            res = self._post_json("/api/generate", payload)
            return {
                "ok": True,
                "model": chosen,
                "image_path": str(img_file),
                "response": str(res.get("response", "")).strip(),
                "total_duration_ms": round(float(res.get("total_duration", 0)) / 1e6, 1),
            }
        except Exception as exc:
            return {"ok": False, "model": chosen, "image_path": str(img_file), "error": str(exc)}

    def summarize_logs(self, logs: list[dict[str, Any]], model: str | None = None) -> dict[str, Any]:
        """Summarize recent Agent_GUI action logs offline using the local Ollama model."""
        if not logs:
            return {"ok": True, "model": self.default_model, "count": 0, "summary": "No recent actions logged."}
        compact = [
            f"- {entry.get('action')} [{entry.get('status')}] executed={entry.get('executed')}"
            for entry in logs[-40:]
        ]
        system = "Summarize these GUI agent action logs in 2-4 concise bullet points. Mention failures or dry_run counts."
        prompt = "Recent actions:\n" + "\n".join(compact)
        res = self.ask(prompt, system=system, model=model, json_mode=False)
        if not res.get("ok"):
            return res
        return {
            "ok": True,
            "model": res["model"],
            "count": len(logs),
            "summary": res["response"],
            "duration_ms": res.get("total_duration_ms"),
        }
