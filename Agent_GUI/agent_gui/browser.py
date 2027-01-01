"""Local Browser Bridge for Agent_GUI (Chrome / Edge / Brave via DevTools HTTP + CDP WebSocket).

Zero-dependency stdlib client for launching the preferred browser, listing tabs, opening/closing
tabs, evaluating JS, reading page text, and clicking CSS selectors on a locally running Chromium
browser started with `--remote-debugging-port=9222`.
Respects SafetyGuard for mutating browser actions (launch/open/close/eval_js/click_selector).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .safety import SafetyGuard

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

_BROWSER_CANDIDATES: dict[str, list[str]] = {
    "brave": [
        r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe",
        "brave",
    ],
    "chrome": [
        r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
        r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
        r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
        "chrome",
    ],
    "edge": [
        r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
        r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
        "msedge",
    ],
    "firefox": [
        r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
        r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
        "firefox",
    ],
}


def _ws_send_frame(sock: socket.socket, payload: bytes, opcode: int = 0x1) -> None:
    """Send a masked RFC 6455 client frame."""
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes from a socket or raise ConnectionError."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket closed unexpectedly")
        buf.extend(chunk)
    return bytes(buf)


def _ws_recv_message(sock: socket.socket) -> str:
    """Read one complete RFC 6455 text message (handling fragmentation and pings)."""
    fragments = bytearray()
    while True:
        b1, b2 = _recv_exact(sock, 2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if masked else b""
        data = _recv_exact(sock, length) if length else b""
        if masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        if opcode == 0x9:  # ping -> pong
            _ws_send_frame(sock, data, opcode=0xA)
            continue
        if opcode == 0x8:  # close
            raise ConnectionError("WebSocket closed by browser")
        if opcode in (0x0, 0x1, 0x2):
            fragments.extend(data)
            if fin:
                return fragments.decode("utf-8", errors="replace")


def _cdp_call(ws_url: str, method: str, params: dict[str, Any] | None = None, timeout: float = 5.0) -> dict[str, Any]:
    """Perform a single Chrome DevTools Protocol call over a minimal stdlib WebSocket."""
    parsed = urllib.parse.urlparse(ws_url)
    if parsed.scheme != "ws":
        raise ValueError(f"Unsupported CDP WebSocket scheme: {parsed.scheme}")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    key = base64.b64encode(os.urandom(16)).decode("ascii")
    expected_accept = base64.b64encode(
        hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
    ).decode("ascii")

    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))

        header_buf = bytearray()
        while b"\r\n\r\n" not in header_buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError("Handshake closed before HTTP headers completed")
            header_buf.extend(chunk)
        header_text = header_buf.split(b"\r\n\r\n", 1)[0].decode("latin-1", errors="replace")
        if "101" not in header_text.splitlines()[0]:
            raise ConnectionError(f"WebSocket upgrade rejected: {header_text.splitlines()[0]}")
        if expected_accept not in header_text:
            raise ConnectionError("WebSocket Sec-WebSocket-Accept mismatch")

        req_id = 1
        payload = json.dumps({"id": req_id, "method": method, "params": params or {}}).encode("utf-8")
        _ws_send_frame(sock, payload, opcode=0x1)

        while True:
            msg = json.loads(_ws_recv_message(sock))
            if msg.get("id") == req_id:
                try:
                    _ws_send_frame(sock, b"", opcode=0x8)
                except OSError:
                    pass
                return msg


class BrowserBridge:
    """Connects Agent_GUI to a local Chromium browser's remote debugging port."""

    def __init__(self, cfg: dict[str, Any], safety: SafetyGuard) -> None:
        b_cfg = cfg.get("browser", {})
        self.debug_host: str = str(b_cfg.get("debug_host", "127.0.0.1"))
        self.debug_port: int = int(b_cfg.get("debug_port", 9222))
        self.timeout_sec: float = float(b_cfg.get("timeout_sec", 5.0))
        self.priority: list[str] = [str(x).lower() for x in b_cfg.get("priority", ["brave", "chrome", "edge", "firefox"])]
        self.safety = safety

    def find_preferred_browser(self) -> tuple[str | None, str | None]:
        """Return (browser_name, executable_path) following configured priority."""
        for name in self.priority:
            for candidate in _BROWSER_CANDIDATES.get(name, [name]):
                expanded = os.path.expandvars(candidate)
                if Path(expanded).is_file():
                    return name, expanded
                found = shutil.which(expanded)
                if found:
                    return name, found
        return None, None

    def launch_browser(self, url: str | None = None, remote_debugging: bool = False) -> dict[str, Any]:
        """Launch the highest-priority installed browser (Brave -> Chrome -> Edge -> Firefox)."""
        name, exe = self.find_preferred_browser()
        if not name or not exe:
            return {"executed": False, "status": "error", "error": f"No supported browser found in priority: {self.priority}"}
        target = (url or "").strip() or None
        if target and not target.startswith(("http://", "https://")):
            return {"executed": False, "status": "error", "error": "URL must start with http:// or https://"}
        params = {"browser": name, "url": target, "remote_debugging": bool(remote_debugging)}
        allowed, status = self.safety.check_allowed("browser_launch", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        args = [exe]
        if remote_debugging and name in ("brave", "chrome", "edge"):
            args.append(f"--remote-debugging-port={self.debug_port}")
        if target:
            args.append(target)
        try:
            proc = subprocess.Popen(args)
            self.safety.log_action("browser_launch", params, executed=True, status="ok", result={"pid": proc.pid, "exe": exe})
            return {"executed": True, "status": "ok", "browser": name, "exe": exe, "pid": proc.pid}
        except Exception as exc:
            self.safety.log_action("browser_launch", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}

    @property
    def base_url(self) -> str:
        return f"http://{self.debug_host}:{self.debug_port}"

    def _request_json(self, path: str, method: str = "GET") -> Any:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def _request_text(self, path: str, method: str = "GET") -> str:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return resp.read().decode("utf-8", errors="replace")

    def _resolve_tab(self, tab_id: str | None = None) -> dict[str, Any]:
        """Resolve a page tab with webSocketDebuggerUrl by tab_id or the first open page tab."""
        items = self._request_json("/json/list")
        pages = [t for t in (items or []) if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
        if not pages:
            raise RuntimeError("No debuggable page tabs found.")
        if tab_id:
            tid = tab_id.strip()
            for t in pages:
                if t.get("id") == tid:
                    return t
            raise RuntimeError(f"Tab not found: {tid}")
        return pages[0]

    def _evaluate_on_tab(self, expression: str, tab_id: str | None = None, await_promise: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
        tab = self._resolve_tab(tab_id)
        resp = _cdp_call(
            tab["webSocketDebuggerUrl"],
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": bool(await_promise),
            },
            timeout=self.timeout_sec,
        )
        return tab, resp

    def status(self) -> dict[str, Any]:
        """Check whether a local Chromium browser remote-debugging endpoint is reachable."""
        try:
            info = self._request_json("/json/version")
            return {
                "ok": True,
                "connected": True,
                "endpoint": self.base_url,
                "browser": info.get("Browser"),
                "protocol_version": info.get("Protocol-Version"),
            }
        except Exception as exc:
            return {
                "ok": False,
                "connected": False,
                "endpoint": self.base_url,
                "error": str(exc),
                "hint": f"Start Brave/Chrome/Edge with --remote-debugging-port={self.debug_port}",
            }

    def list_tabs(self) -> dict[str, Any]:
        """List open page tabs with id, title, url, and type."""
        try:
            items = self._request_json("/json/list")
            tabs = [
                {
                    "id": t.get("id"),
                    "title": t.get("title"),
                    "url": t.get("url"),
                    "type": t.get("type"),
                }
                for t in (items or [])
                if t.get("type") == "page"
            ]
            return {"ok": True, "count": len(tabs), "tabs": tabs}
        except Exception as exc:
            return {
                "ok": False,
                "count": 0,
                "tabs": [],
                "error": str(exc),
                "hint": f"Start Brave/Chrome/Edge with --remote-debugging-port={self.debug_port}",
            }

    def open_url(self, url: str) -> dict[str, Any]:
        """Open a new browser tab at url (gated by SafetyGuard)."""
        target = (url or "").strip()
        if not target.startswith(("http://", "https://")):
            return {"executed": False, "status": "error", "error": "URL must start with http:// or https://"}
        params = {"url": target}
        allowed, status = self.safety.check_allowed("browser_open", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        try:
            encoded = urllib.parse.quote(target, safe="")
            data = self._request_json(f"/json/new?{encoded}", method="PUT")
            self.safety.log_action("browser_open", params, executed=True, status="ok", result={"id": data.get("id")})
            return {
                "executed": True,
                "status": "ok",
                "tab": {"id": data.get("id"), "title": data.get("title"), "url": data.get("url")},
            }
        except Exception as exc:
            self.safety.log_action("browser_open", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}

    def close_tab(self, tab_id: str) -> dict[str, Any]:
        """Close an open browser tab by ID (gated by SafetyGuard)."""
        tid = (tab_id or "").strip()
        if not tid:
            return {"executed": False, "status": "error", "error": "tab_id cannot be empty."}
        params = {"tab_id": tid}
        allowed, status = self.safety.check_allowed("browser_close", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        try:
            encoded = urllib.parse.quote(tid, safe="")
            msg = self._request_text(f"/json/close/{encoded}", method="GET").strip()
            self.safety.log_action("browser_close", params, executed=True, status="ok", result={"response": msg})
            return {"executed": True, "status": "ok", "tab_id": tid, "response": msg}
        except Exception as exc:
            self.safety.log_action("browser_close", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}

    def eval_js(self, expression: str, tab_id: str | None = None, await_promise: bool = True) -> dict[str, Any]:
        """Evaluate JavaScript in a tab via CDP Runtime.evaluate (gated by SafetyGuard)."""
        expr = (expression or "").strip()
        if not expr:
            return {"executed": False, "status": "error", "error": "expression cannot be empty."}
        params = {"expression": expr[:200], "tab_id": tab_id, "await_promise": bool(await_promise)}
        allowed, status = self.safety.check_allowed("browser_eval_js", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        try:
            tab, resp = self._evaluate_on_tab(expr, tab_id=tab_id, await_promise=await_promise)
            res = resp.get("result", {})
            if "exceptionDetails" in res:
                exc_text = res["exceptionDetails"].get("text", "JavaScript exception")
                self.safety.log_action("browser_eval_js", params, executed=True, status="error", result={"error": exc_text})
                return {"executed": True, "status": "error", "tab_id": tab.get("id"), "error": exc_text, "details": res["exceptionDetails"]}
            remote_obj = res.get("result", {})
            value = remote_obj.get("value")
            out = {
                "executed": True,
                "status": "ok",
                "tab_id": tab.get("id"),
                "url": tab.get("url"),
                "type": remote_obj.get("type"),
                "value": value,
            }
            self.safety.log_action("browser_eval_js", params, executed=True, status="ok", result={"type": out["type"]})
            return out
        except Exception as exc:
            self.safety.log_action("browser_eval_js", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}

    def read_text(self, selector: str | None = None, tab_id: str | None = None, max_chars: int = 8000) -> dict[str, Any]:
        """Read visible text from the page body or a CSS selector (read-only)."""
        cap = max(100, min(int(max_chars), 50000))
        sel_json = json.dumps(selector.strip()) if selector and selector.strip() else "null"
        expr = f"""(() => {{
            const sel = {sel_json};
            const el = sel ? document.querySelector(sel) : document.body;
            if (!el) return {{ found: false, title: document.title, url: location.href, text: "" }};
            const raw = (el.innerText || el.textContent || "").trim();
            return {{
                found: true,
                title: document.title,
                url: location.href,
                length: raw.length,
                truncated: raw.length > {cap},
                text: raw.slice(0, {cap})
            }};
        }})()"""
        try:
            tab, resp = self._evaluate_on_tab(expr, tab_id=tab_id, await_promise=False)
            res = resp.get("result", {})
            if "exceptionDetails" in res:
                return {"ok": False, "error": res["exceptionDetails"].get("text", "JavaScript exception")}
            val = res.get("result", {}).get("value") or {}
            return {
                "ok": bool(val.get("found", False)),
                "tab_id": tab.get("id"),
                "selector": selector,
                "title": val.get("title"),
                "url": val.get("url"),
                "length": val.get("length", 0),
                "truncated": val.get("truncated", False),
                "text": val.get("text", ""),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc), "hint": f"Start Brave/Chrome/Edge with --remote-debugging-port={self.debug_port}"}

    def click_selector(self, selector: str, tab_id: str | None = None) -> dict[str, Any]:
        """Scroll an element matching a CSS selector into view and click it (gated by SafetyGuard)."""
        sel = (selector or "").strip()
        if not sel:
            return {"executed": False, "status": "error", "error": "selector cannot be empty."}
        params = {"selector": sel, "tab_id": tab_id}
        allowed, status = self.safety.check_allowed("browser_click_selector", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        expr = f"""(() => {{
            const el = document.querySelector({json.dumps(sel)});
            if (!el) return {{ clicked: false, error: "Element not found" }};
            el.scrollIntoView({{ block: "center", inline: "center" }});
            el.click();
            return {{
                clicked: true,
                tag: el.tagName,
                text: (el.innerText || el.textContent || "").trim().slice(0, 120)
            }};
        }})()"""
        try:
            tab, resp = self._evaluate_on_tab(expr, tab_id=tab_id, await_promise=False)
            res = resp.get("result", {})
            if "exceptionDetails" in res:
                exc_text = res["exceptionDetails"].get("text", "JavaScript exception")
                self.safety.log_action("browser_click_selector", params, executed=True, status="error", result={"error": exc_text})
                return {"executed": True, "status": "error", "tab_id": tab.get("id"), "error": exc_text}
            val = res.get("result", {}).get("value") or {}
            ok = bool(val.get("clicked", False))
            out = {
                "executed": True,
                "status": "ok" if ok else "not_found",
                "tab_id": tab.get("id"),
                "selector": sel,
                **val,
            }
            self.safety.log_action("browser_click_selector", params, executed=True, status=out["status"], result=val)
            return out
        except Exception as exc:
            self.safety.log_action("browser_click_selector", params, executed=False, status="error", result={"error": str(exc)})
            return {"executed": False, "status": "error", "error": str(exc)}
