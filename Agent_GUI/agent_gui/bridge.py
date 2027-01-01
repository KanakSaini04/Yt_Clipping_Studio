"""Local File-Queue Bridge for Agent_GUI.

Allows any AI agent with project-folder file access (even without HTTP/localhost access)
to send JSON commands through `work/queue/inbox/*.json` and read responses from
`work/queue/outbox/*.json` executed inside the live Windows desktop session.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .browser import BrowserBridge
from .config import resolve_path
from .eyes import Eyes
from .hands import Hands
from .local_brain import LocalBrain
from .macro import MacroStore
from .media import MediaTool
from .safety import SafetyGuard
from .system_tools import SystemTools
from .terminal import TerminalTool


SUPPORTED_ACTIONS = (
    "health",
    "eyes.screen_size",
    "eyes.capture",
    "eyes.window",
    "eyes.windows",
    "eyes.elements",
    "eyes.ocr",
    "eyes.find_text",
    "eyes.wait_for_text",
    "eyes.wait_for_window",
    "eyes.find_image",
    "hands.move",
    "hands.click",
    "hands.find_and_click",
    "hands.drag",
    "hands.scroll",
    "hands.type",
    "hands.hotkey",
    "hands.focus",
    "hands.window_action",
    "terminal.run",
    "terminal.open",
    "media.info",
    "media.extract_frames",
    "media.audio_stats",
    "browser.launch",
    "browser.status",
    "browser.tabs",
    "browser.open",
    "browser.close",
    "browser.eval_js",
    "browser.read_text",
    "browser.click_selector",
    "clipboard.get",
    "clipboard.set",
    "system.monitors",
    "system.pixel",
    "system.screen_diff",
    "system.processes",
    "system.kill_process",
    "system.stats",
    "system.event_logs",
    "system.git_status",
    "system.speak",
    "system.notify",
    "system.volume",
    "system.env_check",
    "files.search",
    "files.read",
    "files.write",
    "brain.status",
    "brain.ask",
    "brain.choose_ocr_target",
    "brain.look",
    "brain.summarize_logs",
    "macro.save",
    "macro.list",
    "macro.get",
    "macro.delete",
    "macro.replay",
    "safety.status",
    "safety.set_dry_run",
    "safety.kill",
    "safety.reset",
    "logs",
)


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)


class FileQueueBridge:
    """Watches inbox/*.json and writes results to outbox/*.json on a daemon thread."""

    def __init__(
        self,
        cfg: dict[str, Any],
        safety: SafetyGuard,
        eyes: Eyes,
        hands: Hands,
        terminal: TerminalTool,
        media: MediaTool | None = None,
        system: SystemTools | None = None,
        browser: BrowserBridge | None = None,
        brain: LocalBrain | None = None,
        macros: MacroStore | None = None,
    ) -> None:
        b_cfg = cfg.get("bridge", {})
        self.queue_dir: Path = resolve_path(b_cfg.get("queue_dir", "work/queue"))
        self.inbox_dir: Path = self.queue_dir / "inbox"
        self.outbox_dir: Path = self.queue_dir / "outbox"
        self.status_file: Path = self.queue_dir / "status.json"
        self.poll_interval: float = max(0.05, float(b_cfg.get("poll_interval_sec", 0.2)))

        self.safety = safety
        self.eyes = eyes
        self.hands = hands
        self.terminal = terminal
        self.media = media if media is not None else MediaTool(cfg)
        self.system = system if system is not None else SystemTools(safety)
        self.browser = browser if browser is not None else BrowserBridge(cfg, safety)
        self.brain = brain if brain is not None else LocalBrain(cfg)
        self.macros = macros if macros is not None else MacroStore(cfg, safety)

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)

    def _write_status(self, running: bool) -> None:
        _atomic_write_json(
            self.status_file,
            {
                "running": running,
                "pid": os.getpid(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "inbox": str(self.inbox_dir),
                "outbox": str(self.outbox_dir),
                "safety": self.safety.status(),
                "actions": list(SUPPORTED_ACTIONS),
            },
        )

    def dispatch(self, action: str, params: dict[str, Any]) -> Any:
        a = (action or "").strip().lower()
        p = params or {}

        if a == "health":
            return {"ok": True, "project": "Agent_GUI", "bridge": "file_queue", "safety": self.safety.status()}

        # Eyes
        if a == "eyes.screen_size":
            return self.eyes.get_screen_size()
        if a == "eyes.capture":
            return self.eyes.capture_screen(
                save=bool(p.get("save", True)),
                return_base64=bool(p.get("return_base64", False)),
                max_width=int(p.get("max_width", 1280)),
            )
        if a == "eyes.window":
            return self.eyes.get_active_window()
        if a == "eyes.windows":
            return self.eyes.list_windows(limit=int(p.get("limit", 30)))
        if a == "eyes.elements":
            return self.eyes.list_ui_elements(limit=int(p.get("limit", 80)))
        if a == "eyes.ocr":
            return self.eyes.read_text_ocr(image_path=p.get("image_path"))
        if a == "eyes.find_text":
            return self.eyes.find_text(
                query=str(p.get("query", "")),
                image_path=p.get("image_path"),
                exact=bool(p.get("exact", False)),
            )
        if a == "eyes.wait_for_text":
            return self.eyes.wait_for_text(
                query=str(p.get("query", "")),
                timeout_sec=float(p.get("timeout_sec", 10.0)),
                poll_sec=float(p.get("poll_sec", 0.5)),
                exact=bool(p.get("exact", False)),
            )
        if a == "eyes.wait_for_window":
            return self.eyes.wait_for_window(
                title_substring=str(p.get("title_substring", "")),
                timeout_sec=float(p.get("timeout_sec", 10.0)),
                poll_sec=float(p.get("poll_sec", 0.5)),
            )
        if a == "eyes.find_image":
            return self.eyes.find_image(
                template_path=str(p.get("template_path", "")),
                image_path=p.get("image_path"),
                threshold=float(p.get("threshold", 0.85)),
                max_matches=int(p.get("max_matches", 5)),
            )

        # Hands
        if a == "hands.move":
            return self.hands.move_mouse(
                int(p["x"]),
                int(p["y"]),
                duration=float(p.get("duration", 0.2)),
            )
        if a == "hands.click":
            return self.hands.click(
                x=int(p["x"]) if p.get("x") is not None else None,
                y=int(p["y"]) if p.get("y") is not None else None,
                button=str(p.get("button", "left")),
                clicks=int(p.get("clicks", 1)),
            )
        if a == "hands.find_and_click":
            text = str(p.get("text", ""))
            found = self.eyes.find_text(query=text, exact=bool(p.get("exact", False)))
            if not found.get("ok"):
                return {"executed": False, "status": "ocr_error", "query": text, "error": found.get("error")}
            matches = found.get("matches", [])
            if not matches:
                return {"executed": False, "status": "not_found", "query": text, "match_count": 0}
            idx = max(0, min(int(p.get("match_index", 0)), len(matches) - 1))
            target = matches[idx]
            click_res = self.hands.click(
                x=target["center_x"],
                y=target["center_y"],
                button=str(p.get("button", "left")),
                clicks=int(p.get("clicks", 1)),
            )
            return {
                **click_res,
                "query": text,
                "match_count": len(matches),
                "match_index": idx,
                "target": target,
            }
        if a == "hands.drag":
            return self.hands.drag(
                int(p["x1"]),
                int(p["y1"]),
                int(p["x2"]),
                int(p["y2"]),
                duration=float(p.get("duration", 0.4)),
                button=str(p.get("button", "left")),
            )
        if a == "hands.scroll":
            return self.hands.scroll(
                clicks=int(p["clicks"]),
                x=int(p["x"]) if p.get("x") is not None else None,
                y=int(p["y"]) if p.get("y") is not None else None,
            )
        if a == "hands.type":
            return self.hands.type_text(text=str(p.get("text", "")), interval=float(p.get("interval", 0.02)))
        if a == "hands.hotkey":
            return self.hands.press_hotkey(keys=list(p.get("keys", [])))
        if a == "hands.focus":
            return self.hands.focus_window(title_contains=str(p.get("title_contains", "")))
        if a == "hands.window_action":
            return self.hands.window_action(
                title_contains=str(p.get("title_contains", "")),
                action=str(p.get("action", "restore")),
            )

        # Terminal
        if a == "terminal.run":
            return self.terminal.run_command(
                command=str(p.get("command", "")),
                shell=str(p.get("shell", "powershell")),
                cwd=p.get("cwd"),
                timeout=int(p.get("timeout", 30)),
            )
        if a == "terminal.open":
            return self.terminal.open_terminal(
                shell=str(p.get("shell", "powershell")),
                cwd=p.get("cwd"),
                command=p.get("command"),
            )

        # Media
        if a == "media.info":
            return self.media.get_info(str(p.get("file_path", "")))
        if a == "media.extract_frames":
            return self.media.extract_frames(
                file_path=str(p.get("file_path", "")),
                interval_sec=float(p.get("interval_sec", 2.0)),
                max_frames=int(p.get("max_frames", 8)),
                max_width=int(p.get("max_width", 1280)),
            )
        if a == "media.audio_stats":
            return self.media.audio_stats(str(p.get("file_path", "")))

        # System utilities & Clipboard
        if a == "clipboard.get":
            return self.system.clipboard_get()
        if a == "clipboard.set":
            return self.system.clipboard_set(str(p.get("text", "")))
        if a == "system.monitors":
            return self.system.list_monitors()
        if a == "system.pixel":
            return self.system.sample_pixel(int(p["x"]), int(p["y"]))
        if a == "system.screen_diff":
            return self.system.screen_diff(str(p.get("before_path", "")), str(p.get("after_path", "")))
        if a == "system.processes":
            return self.system.list_processes(limit=int(p.get("limit", 25)), name_filter=p.get("name_filter"))
        if a == "system.kill_process":
            return self.system.kill_process(int(p["pid"]))
        if a == "system.stats":
            return self.system.system_stats()
        if a == "system.event_logs":
            return self.system.read_event_logs(
                log_name=str(p.get("log_name", "Application")),
                level=str(p.get("level", "Error")),
                limit=int(p.get("limit", 15)),
            )
        if a == "system.git_status":
            return self.system.git_status(str(p.get("repo_dir", ".")))
        if a == "system.speak":
            return self.system.speak(str(p.get("text", "")))
        if a == "system.notify":
            return self.system.notify(str(p.get("title", "Agent_GUI")), str(p.get("message", "")))
        if a == "system.volume":
            return self.system.volume(str(p.get("action", "mute")), steps=int(p.get("steps", 5)))
        if a == "files.search":
            return self.system.file_search(
                str(p.get("root_dir", ".")),
                pattern=str(p.get("pattern", "*")),
                extension=p.get("extension"),
                modified_within_days=p.get("modified_within_days"),
                max_results=int(p.get("max_results", 50)),
            )
        if a == "files.read":
            return self.system.file_read(
                str(p.get("path", "")),
                start_line=p.get("start_line"),
                end_line=p.get("end_line"),
                max_chars=int(p.get("max_chars", 16000)),
            )
        if a == "files.write":
            return self.system.file_write(
                str(p.get("path", "")),
                str(p.get("content", "")),
                append=bool(p.get("append", False)),
            )
        if a == "system.env_check":
            return self.system.env_check()

        # Browser (local Chromium CDP)
        if a == "browser.launch":
            return self.browser.launch_browser(
                url=p.get("url"),
                remote_debugging=bool(p.get("remote_debugging", False)),
            )
        if a == "browser.status":
            return self.browser.status()
        if a == "browser.tabs":
            return self.browser.list_tabs()
        if a == "browser.open":
            return self.browser.open_url(str(p.get("url", "")))
        if a == "browser.close":
            return self.browser.close_tab(str(p.get("tab_id", "")))
        if a == "browser.eval_js":
            return self.browser.eval_js(
                str(p.get("expression", "")),
                tab_id=p.get("tab_id"),
                await_promise=bool(p.get("await_promise", True)),
            )
        if a == "browser.read_text":
            return self.browser.read_text(
                selector=p.get("selector"),
                tab_id=p.get("tab_id"),
                max_chars=int(p.get("max_chars", 8000)),
            )
        if a == "browser.click_selector":
            return self.browser.click_selector(
                str(p.get("selector", "")),
                tab_id=p.get("tab_id"),
            )

        # Local Offline Brain (Ollama)
        if a == "brain.status":
            return self.brain.status()
        if a == "brain.ask":
            return self.brain.ask(
                prompt=str(p.get("prompt", "")),
                system=p.get("system"),
                model=p.get("model"),
                json_mode=bool(p.get("json_mode", False)),
            )
        if a == "brain.choose_ocr_target":
            ocr_lines = p.get("ocr_lines")
            if ocr_lines is None:
                ocr_res = self.eyes.read_text_ocr(image_path=p.get("image_path"))
                if not ocr_res.get("ok"):
                    return ocr_res
                ocr_lines = ocr_res.get("lines", [])
            return self.brain.choose_ocr_target(
                goal=str(p.get("goal", "")),
                ocr_lines=ocr_lines,
                model=p.get("model"),
                max_lines=int(p.get("max_lines", 80)),
            )
        if a == "brain.look":
            target = p.get("image_path")
            if not target:
                cap = self.eyes.capture_screen(save=True, return_base64=False)
                target = cap["path"]
            return self.brain.look(
                prompt=str(p.get("prompt", "Describe what you see on this screen concisely.")),
                image_path=str(target),
                model=p.get("model"),
            )
        if a == "brain.summarize_logs":
            logs = self.safety.read_logs(limit=int(p.get("limit", 30)))
            return self.brain.summarize_logs(logs, model=p.get("model"))

        # Macros (save/list/get/delete/replay)
        if a == "macro.save":
            return self.macros.save(
                name=str(p.get("name", "")),
                steps=list(p.get("steps") or []),
                description=str(p.get("description", "")),
            )
        if a == "macro.list":
            return self.macros.list_macros()
        if a == "macro.get":
            return self.macros.get(str(p.get("name", "")))
        if a == "macro.delete":
            return self.macros.delete(str(p.get("name", "")))
        if a == "macro.replay":
            return self.macros.replay(
                str(p.get("name", "")),
                self.dispatch,
                stop_on_error=bool(p.get("stop_on_error", True)),
            )

        # Safety & logs
        if a == "safety.status":
            return self.safety.status()
        if a == "safety.set_dry_run":
            res = self.safety.set_dry_run(bool(p.get("enabled", True)))
            self._write_status(True)
            return res
        if a == "safety.kill":
            res = self.safety.trigger_kill(reason="file_queue")
            self._write_status(True)
            return res
        if a == "safety.reset":
            res = self.safety.reset_kill()
            self._write_status(True)
            return res
        if a == "logs":
            return self.safety.read_logs(limit=int(p.get("limit", 50)))

        raise ValueError(f"Unknown action: {action!r}. Supported: {', '.join(SUPPORTED_ACTIONS)}")

    def process_one(self, req_path: Path) -> Path:
        out_path = self.outbox_dir / req_path.name
        started = datetime.now(timezone.utc).isoformat()
        try:
            req = json.loads(req_path.read_text(encoding="utf-8"))
            req_id = req.get("id", req_path.stem)
            action = str(req.get("action", ""))
            params = req.get("params") or {}
            data = self.dispatch(action, params)
            response: dict[str, Any] = {
                "id": req_id,
                "action": action,
                "ok": True,
                "started_at": started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "result": data,
            }
        except Exception as exc:
            response = {
                "id": req_path.stem,
                "ok": False,
                "started_at": started,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error": str(exc),
            }
        finally:
            try:
                req_path.unlink(missing_ok=True)
            except Exception:
                pass
        _atomic_write_json(out_path, response)
        return out_path

    def _loop(self) -> None:
        self._write_status(True)
        while not self._stop.is_set():
            try:
                files = sorted(p for p in self.inbox_dir.glob("*.json") if p.is_file())
                for req_path in files:
                    if self._stop.is_set():
                        break
                    self.process_one(req_path)
            except Exception:
                pass
            self._stop.wait(self.poll_interval)
        self._write_status(False)

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="agent-gui-file-bridge", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
