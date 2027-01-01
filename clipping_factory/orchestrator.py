"""Persistent SQLite job queue, state machine, dual-workflow router, and event replay."""

from __future__ import annotations

import json
import uuid
from typing import Any

from .db import Database, is_kill_switch_active, utc_now
from .security import redact_data

# Exact job lifecycle from Master Plan Section 7
JOB_STATES = (
    "received",
    "permission_check",
    "queued",
    "inspecting",
    "transcribing",
    "analysing",
    "selecting",
    "rendering",
    "quality_check",
    "compliance_check",
    "ready_to_publish",
    "publishing",
    "published",
    "submission_pending",
    "submitted",
    "approved",
    "payout_pending",
    "paid",
    "needs_owner_review",
    "failed",
    "dead_letter",
    "takedown_stopped",
)

# Workflow A (ready-made clips) skips long-form transcription/clipping stages.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "received": {"permission_check", "needs_owner_review", "failed"},
    "permission_check": {"queued", "needs_owner_review", "failed"},
    "queued": {"inspecting", "failed", "takedown_stopped"},
    "inspecting": {"transcribing", "quality_check", "failed", "takedown_stopped"},
    "transcribing": {"analysing", "failed", "takedown_stopped"},
    "analysing": {"selecting", "failed", "takedown_stopped"},
    "selecting": {"rendering", "failed", "takedown_stopped"},
    "rendering": {"quality_check", "failed", "takedown_stopped"},
    "quality_check": {"compliance_check", "rendering", "needs_owner_review", "failed", "takedown_stopped"},
    "compliance_check": {"ready_to_publish", "needs_owner_review", "failed", "takedown_stopped"},
    "ready_to_publish": {"publishing", "takedown_stopped", "failed"},
    "publishing": {"published", "failed", "takedown_stopped"},
    "published": {"submission_pending", "takedown_stopped"},
    "submission_pending": {"submitted", "failed", "needs_owner_review"},
    "submitted": {"approved", "needs_owner_review", "failed"},
    "approved": {"payout_pending", "paid"},
    "payout_pending": {"paid", "failed"},
    "paid": set(),
    "needs_owner_review": {"queued", "permission_check", "failed", "takedown_stopped"},
    "failed": {"queued", "dead_letter", "needs_owner_review"},
    "dead_letter": {"queued"},
    "takedown_stopped": set(),
}

IN_FLIGHT_STATES = {
    "inspecting",
    "transcribing",
    "analysing",
    "selecting",
    "rendering",
    "quality_check",
    "compliance_check",
    "publishing",
}


class JobOrchestrator:
    """Single source of truth for job states, retries, kill switch, and event replay."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def register_source(
        self,
        *,
        source_id: str,
        campaign_id: str,
        asset_kind: str,
        local_path: str = "",
        source_url: str = "",
        file_sha256: str = "",
        permission_evidence: str = "",
        licence_type: str = "",
        expires_at_utc: str | None = None,
    ) -> dict[str, Any]:
        if asset_kind not in {"long_form_source", "ready_made_clip"}:
            raise ValueError(f"Invalid asset_kind: {asset_kind}")
        now = utc_now()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO source_assets (
                    source_id, campaign_id, asset_kind, local_path, source_url, file_sha256,
                    permission_evidence, licence_type, expires_at_utc, takedown_status, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                """,
                (
                    source_id,
                    campaign_id,
                    asset_kind,
                    local_path,
                    source_url,
                    file_sha256,
                    permission_evidence,
                    licence_type,
                    expires_at_utc,
                    now,
                ),
            )
            conn.commit()
        return {"source_id": source_id, "asset_kind": asset_kind}

    def enqueue_job(
        self,
        *,
        campaign_id: str,
        source_id: str,
        workflow: str,
        dry_run: bool = True,
        max_retries: int = 3,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        if workflow not in {"ready_made_clips", "long_form_source"}:
            raise ValueError(f"Invalid workflow: {workflow}")
        if is_kill_switch_active(self.db):
            raise RuntimeError("Kill switch is active; cannot enqueue new jobs.")

        jid = job_id or f"job_{uuid.uuid4().hex[:12]}"
        now = utc_now()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, campaign_id, source_id, workflow, state, retry_count,
                    max_retries, dry_run, created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, 'received', 0, ?, ?, ?, ?)
                """,
                (jid, campaign_id, source_id, workflow, max_retries, 1 if dry_run else 0, now, now),
            )
            self._append_event(
                conn,
                job_id=jid,
                event_type="job.created",
                from_state=None,
                to_state="received",
                payload={"workflow": workflow, "dry_run": dry_run, "campaign_id": campaign_id},
            )
            conn.commit()
        return self.get_job(jid)

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(f"Job not found: {job_id}")
        return dict(row)

    def _append_event(
        self,
        conn: Any,
        *,
        job_id: str,
        event_type: str,
        from_state: str | None,
        to_state: str,
        payload: dict[str, Any] | None = None,
        correlation_id: str = "",
    ) -> str:
        event_id = f"evt_{uuid.uuid4().hex}"
        conn.execute(
            """
            INSERT INTO job_events (
                event_id, schema_version, job_id, event_type, from_state, to_state,
                correlation_id, payload_json, created_at_utc
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                job_id,
                event_type,
                from_state,
                to_state,
                correlation_id,
                json.dumps(redact_data(payload or {})),
                utc_now(),
            ),
        )
        return event_id

    def transition(
        self,
        job_id: str,
        to_state: str,
        *,
        reason: str = "",
        payload: dict[str, Any] | None = None,
        enforce_kill_switch: bool = True,
    ) -> dict[str, Any]:
        if to_state not in JOB_STATES:
            raise ValueError(f"Unknown job state: {to_state}")
        if enforce_kill_switch and to_state in {"publishing", "ready_to_publish"} and is_kill_switch_active(self.db):
            raise RuntimeError("Kill switch is active; publishing transitions are blocked.")

        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not row:
                raise KeyError(f"Job not found: {job_id}")
            from_state = row["state"]
            workflow = row["workflow"]

            if to_state not in ALLOWED_TRANSITIONS.get(from_state, set()):
                raise ValueError(f"Illegal transition {from_state} -> {to_state} for job {job_id}")

            # Enforce dual-workflow separation (Section 18)
            if workflow == "ready_made_clips" and to_state in {"transcribing", "analysing", "selecting"}:
                raise ValueError(
                    f"Workflow A (ready_made_clips) must not enter long-form stage '{to_state}'."
                )

            now = utc_now()
            conn.execute(
                "UPDATE jobs SET state = ?, last_error = ?, updated_at_utc = ? WHERE job_id = ?",
                (to_state, reason if to_state in {"failed", "dead_letter"} else row["last_error"], now, job_id),
            )
            self._append_event(
                conn,
                job_id=job_id,
                event_type="job.stage",
                from_state=from_state,
                to_state=to_state,
                payload={"reason": reason, **(payload or {})},
            )
            conn.commit()
        return self.get_job(job_id)

    def record_failure(self, job_id: str, error_message: str) -> dict[str, Any]:
        """Apply bounded retry logic and route to dead_letter when retries are exhausted."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not row:
                raise KeyError(f"Job not found: {job_id}")
            retries = int(row["retry_count"]) + 1
            max_retries = int(row["max_retries"])
            from_state = row["state"]
            next_state = "dead_letter" if retries >= max_retries else "failed"
            backoff_sec = min(60 * (2 ** (retries - 1)), 3600)
            recovery = "manual_review" if next_state == "dead_letter" else f"retry_after_{backoff_sec}s"
            now = utc_now()

            conn.execute(
                """
                UPDATE jobs
                SET state = ?, retry_count = ?, last_error = ?, recovery_action = ?, updated_at_utc = ?
                WHERE job_id = ?
                """,
                (next_state, retries, str(redact_data(error_message)), recovery, now, job_id),
            )
            self._append_event(
                conn,
                job_id=job_id,
                event_type="job.failed" if next_state == "failed" else "job.dead_letter",
                from_state=from_state,
                to_state=next_state,
                payload={"retry_count": retries, "max_retries": max_retries, "recovery_action": recovery},
            )
            conn.commit()
        return self.get_job(job_id)

    def recover_stale_jobs(self) -> list[str]:
        """Startup recovery: return interrupted in-flight jobs back to queued."""
        recovered: list[str] = []
        placeholders = ",".join("?" for _ in IN_FLIGHT_STATES)
        with self.db.connect() as conn:
            rows = conn.execute(
                f"SELECT job_id, state FROM jobs WHERE state IN ({placeholders})",
                tuple(IN_FLIGHT_STATES),
            ).fetchall()
            now = utc_now()
            for r in rows:
                jid = r["job_id"]
                conn.execute(
                    "UPDATE jobs SET state = 'queued', recovery_action = 'startup_recovery', updated_at_utc = ? WHERE job_id = ?",
                    (now, jid),
                )
                self._append_event(
                    conn,
                    job_id=jid,
                    event_type="job.recovered",
                    from_state=r["state"],
                    to_state="queued",
                    payload={"reason": "startup_recovery"},
                )
                recovered.append(jid)
            conn.commit()
        return recovered

    def replay_events_since(self, after_seq: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """Cursor-based durable event replay (Section 17.4)."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT event_seq, event_id, schema_version, job_id, event_type,
                       from_state, to_state, correlation_id, payload_json, created_at_utc
                FROM job_events
                WHERE event_seq > ?
                ORDER BY event_seq ASC
                LIMIT ?
                """,
                (after_seq, limit),
            ).fetchall()
        return [
            {
                "event_seq": r["event_seq"],
                "event_id": r["event_id"],
                "schema_version": r["schema_version"],
                "job_id": r["job_id"],
                "event_type": r["event_type"],
                "from_state": r["from_state"],
                "to_state": r["to_state"],
                "correlation_id": r["correlation_id"],
                "payload": json.loads(r["payload_json"]),
                "created_at_utc": r["created_at_utc"],
            }
            for r in rows
        ]
