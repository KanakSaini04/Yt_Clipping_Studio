"""Loopback-only local monitoring API server (Section 17.4).

Uses Python stdlib HTTPServer (zero external installs) with:
- One-time expiring pairing codes -> revocable device bearer tokens
- Cursor-based durable event replay (/events?after_seq=N)
- Owner controls (/controls/kill, /controls/reset-kill, /controls/retry)
- Read-only /health, /status, /jobs, /campaigns, /registry, /finance
"""

from __future__ import annotations

import hashlib
import http.server
import json
import secrets
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .db import Database, is_kill_switch_active, set_kill_switch, utc_now
from .finance import get_financial_summary
from .hardware import run_health_check
from .marketplace import list_registered_platforms
from .orchestrator import JobOrchestrator

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_pairing_code(db: Database, ttl_seconds: int = 300) -> dict[str, str]:
    """Generate a single-use, short-lived pairing code for companion clients."""
    code = f"{secrets.randbelow(900000) + 100000}"
    expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
    codes = db.get_setting("pairing_codes", {})
    codes[code] = {"expires_at_utc": expires, "used": False}
    db.set_setting("pairing_codes", codes)
    return {"pairing_code": code, "expires_at_utc": expires}


def exchange_pairing_code(db: Database, code: str, device_name: str = "android_client") -> dict[str, Any] | None:
    """Exchange a valid single-use pairing code for a revocable bearer token."""
    codes = db.get_setting("pairing_codes", {})
    entry = codes.get(code)
    if not entry or entry.get("used"):
        return None
    exp = datetime.fromisoformat(entry["expires_at_utc"])
    if exp <= datetime.now(timezone.utc):
        return None

    entry["used"] = True
    codes[code] = entry
    db.set_setting("pairing_codes", codes)

    device_id = f"dev_{secrets.token_hex(6)}"
    raw_token = secrets.token_urlsafe(32)
    devices = db.get_setting("paired_devices", {})
    devices[device_id] = {
        "device_name": device_name,
        "token_hash": _hash_token(raw_token),
        "revoked": False,
        "paired_at_utc": utc_now(),
    }
    db.set_setting("paired_devices", devices)
    db.log_audit(
        actor="monitoring_server",
        action="device_paired",
        target_type="device",
        target_id=device_id,
        decision="allowed",
        details={"device_name": device_name},
    )
    return {"device_id": device_id, "access_token": raw_token, "device_name": device_name}


def revoke_device(db: Database, device_id: str) -> bool:
    devices = db.get_setting("paired_devices", {})
    if device_id not in devices:
        return False
    devices[device_id]["revoked"] = True
    db.set_setting("paired_devices", devices)
    db.log_audit(
        actor="owner",
        action="device_revoked",
        target_type="device",
        target_id=device_id,
        decision="revoked",
    )
    return True


def verify_bearer_token(db: Database, auth_header: str) -> str | None:
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    t_hash = _hash_token(token)
    devices = db.get_setting("paired_devices", {})
    for dev_id, info in devices.items():
        if not info.get("revoked") and secrets.compare_digest(str(info.get("token_hash", "")), t_hash):
            return dev_id
    return None


def make_monitoring_server(
    db: Database,
    host: str = "127.0.0.1",
    port: int = 8788,
) -> http.server.ThreadingHTTPServer:
    """Create loopback-only authenticated monitoring server (default 127.0.0.1)."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep stdout clean

        def _send_json(self, code: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _require_auth(self) -> str | None:
            dev_id = verify_bearer_token(db, self.headers.get("Authorization", ""))
            if not dev_id:
                self._send_json(401, {"error": "unauthorized"})
                return None
            return dev_id

        def _read_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/health":
                self._send_json(
                    200,
                    {
                        "service": "clipping_factory",
                        "version": __version__,
                        "server_time_utc": utc_now(),
                        "db_integrity_ok": db.integrity_check(),
                        "kill_switch_active": is_kill_switch_active(db),
                    },
                )
                return

            if not self._require_auth():
                return

            if path == "/status":
                with db.connect() as conn:
                    job_counts = {
                        r["state"]: r["cnt"]
                        for r in conn.execute("SELECT state, COUNT(*) AS cnt FROM jobs GROUP BY state").fetchall()
                    }
                    camp_count = conn.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
                self._send_json(
                    200,
                    {
                        "version": __version__,
                        "kill_switch_active": is_kill_switch_active(db),
                        "campaigns": camp_count,
                        "jobs_by_state": job_counts,
                        "financial_summary_inr": get_financial_summary(db),
                        "hardware": run_health_check(PROJECT_ROOT),
                    },
                )
            elif path == "/jobs":
                with db.connect() as conn:
                    rows = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY updated_at_utc DESC LIMIT 100").fetchall()]
                self._send_json(200, {"jobs": rows})
            elif path == "/events":
                after_seq = int(qs.get("after_seq", ["0"])[0])
                limit = min(int(qs.get("limit", ["100"])[0]), 500)
                events = JobOrchestrator(db).replay_events_since(after_seq=after_seq, limit=limit)
                self._send_json(200, {"after_seq": after_seq, "events": events})
            elif path == "/campaigns":
                with db.connect() as conn:
                    rows = [dict(r) for r in conn.execute("SELECT campaign_id, platform, title, asset_mode, status, budget_remaining_inr FROM campaigns").fetchall()]
                self._send_json(200, {"campaigns": rows})
            elif path == "/registry":
                self._send_json(200, {"platforms": list_registered_platforms(db)})
            elif path == "/finance":
                self._send_json(200, {"summary_inr": get_financial_summary(db)})
            else:
                self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            body = self._read_body()

            if path == "/pair":
                code = str(body.get("pairing_code", ""))
                device_name = str(body.get("device_name", "android_client"))
                res = exchange_pairing_code(db, code, device_name)
                if not res:
                    self._send_json(403, {"error": "invalid_or_expired_pairing_code"})
                    return
                self._send_json(200, res)
                return

            dev_id = self._require_auth()
            if not dev_id:
                return

            if path == "/controls/kill":
                reason = str(body.get("reason", "remote_client"))
                set_kill_switch(db, True, reason=reason, actor=dev_id)
                self._send_json(200, {"kill_switch_active": True, "reason": reason})
            elif path == "/controls/reset-kill":
                set_kill_switch(db, False, reason="owner_reset", actor=dev_id)
                self._send_json(200, {"kill_switch_active": False})
            elif path == "/controls/retry":
                job_id = str(body.get("job_id", ""))
                if not job_id:
                    self._send_json(400, {"error": "job_id required"})
                    return
                try:
                    updated = JobOrchestrator(db).transition(job_id, "queued", reason="manual_retry")
                    self._send_json(200, {"job": updated})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
            elif path == "/devices/revoke":
                target_id = str(body.get("device_id", ""))
                ok = revoke_device(db, target_id)
                self._send_json(200 if ok else 404, {"revoked": ok, "device_id": target_id})
            else:
                self._send_json(404, {"error": "not_found"})

    return http.server.ThreadingHTTPServer((host, port), Handler)


def serve_forever(db: Database, host: str = "127.0.0.1", port: int = 8788) -> None:
    server = make_monitoring_server(db, host=host, port=port)
    print(f"ClippingFactory monitoring server listening on {host}:{port} (loopback-only)")
    try:
        server.serve_forever()
    finally:
        server.server_close()


def start_in_background(db: Database, host: str = "127.0.0.1", port: int = 0) -> tuple[http.server.ThreadingHTTPServer, threading.Thread]:
    server = make_monitoring_server(db, host=host, port=port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread
