"""Persistent SQLite database layer with versioned migrations and backups.

Implements all 15 minimum tables from Master Plan Section 7 plus append-only
audit_events, platform_registry (Sections 12-13), and experiments (Section 16).
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .security import redact_data

SCHEMA_VERSION = 1

DEFAULT_DB_PATH = (
    Path(__file__).resolve().parent.parent / "work" / "clipping_factory.db"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    owner TEXT NOT NULL,
    title TEXT NOT NULL,
    source_url TEXT,
    asset_mode TEXT NOT NULL CHECK (asset_mode IN ('ready_made_clips', 'long_form_source', 'both', 'unclear')),
    status TEXT NOT NULL DEFAULT 'draft',
    brief_snapshot TEXT,
    brief_hash TEXT,
    permission_evidence TEXT,
    permission_expires_at_utc TEXT,
    starts_at_utc TEXT,
    ends_at_utc TEXT,
    budget_remaining_inr REAL,
    joining_fee_inr REAL NOT NULL DEFAULT 0.0,
    india_eligible INTEGER NOT NULL DEFAULT 0,
    payout_formula TEXT,
    payout_rate_per_1k_inr REAL NOT NULL DEFAULT 0.0,
    payout_cap_inr REAL,
    min_withdrawal_inr REAL NOT NULL DEFAULT 0.0,
    payout_method TEXT,
    submission_method TEXT NOT NULL DEFAULT 'manual',
    originality_plan TEXT,
    takedown_contact TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaign_rules (
    rule_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    allowed_platforms_json TEXT NOT NULL,
    allowed_transformations_json TEXT NOT NULL,
    required_tags_json TEXT NOT NULL,
    required_disclosure TEXT,
    required_branding TEXT,
    prohibited_content_json TEXT NOT NULL,
    min_duration_sec REAL NOT NULL DEFAULT 15.0,
    max_duration_sec REAL NOT NULL DEFAULT 60.0,
    daily_post_cap INTEGER NOT NULL DEFAULT 3,
    exclusivity_notes TEXT,
    view_eligibility_notes TEXT,
    territory TEXT NOT NULL DEFAULT 'IN',
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS source_assets (
    source_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    asset_kind TEXT NOT NULL CHECK (asset_kind IN ('long_form_source', 'ready_made_clip')),
    local_path TEXT,
    source_url TEXT,
    file_sha256 TEXT,
    permission_evidence TEXT,
    licence_type TEXT,
    expires_at_utc TEXT,
    takedown_status TEXT NOT NULL DEFAULT 'active',
    duration_sec REAL,
    width INTEGER,
    height INTEGER,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    workflow TEXT NOT NULL CHECK (workflow IN ('ready_made_clips', 'long_form_source')),
    state TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    last_error TEXT,
    recovery_action TEXT,
    dry_run INTEGER NOT NULL DEFAULT 1,
    locked_at_utc TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id),
    FOREIGN KEY (source_id) REFERENCES source_assets(source_id)
);

CREATE TABLE IF NOT EXISTS job_events (
    event_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    schema_version INTEGER NOT NULL DEFAULT 1,
    job_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT,
    correlation_id TEXT,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transcripts (
    transcript_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    language TEXT NOT NULL,
    engine TEXT NOT NULL,
    model_name TEXT,
    text TEXT NOT NULL,
    segments_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (source_id) REFERENCES source_assets(source_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clip_candidates (
    candidate_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    hook_text TEXT,
    rationale TEXT,
    score REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'proposed',
    rejection_reason TEXT,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES source_assets(source_id)
);

CREATE TABLE IF NOT EXISTS clips (
    clip_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    candidate_id TEXT,
    origin_workflow TEXT NOT NULL CHECK (origin_workflow IN ('ready_made_clips', 'long_form_source')),
    output_path TEXT,
    output_sha256 TEXT,
    source_start_sec REAL,
    source_end_sec REAL,
    duration_sec REAL,
    width INTEGER,
    height INTEGER,
    language TEXT,
    edit_recipe_json TEXT,
    originality_and_monetization_risk TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'generated',
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id),
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id),
    FOREIGN KEY (source_id) REFERENCES source_assets(source_id)
);

CREATE TABLE IF NOT EXISTS quality_results (
    qc_id TEXT PRIMARY KEY,
    clip_id TEXT NOT NULL,
    passed INTEGER NOT NULL,
    technical_checks_json TEXT NOT NULL,
    compliance_checks_json TEXT NOT NULL,
    failures_json TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    checked_at_utc TEXT NOT NULL,
    FOREIGN KEY (clip_id) REFERENCES clips(clip_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS social_accounts (
    account_id TEXT PRIMARY KEY,
    platform TEXT NOT NULL CHECK (platform IN ('youtube', 'instagram')),
    handle TEXT NOT NULL,
    account_type TEXT NOT NULL,
    auth_status TEXT NOT NULL DEFAULT 'unverified',
    token_store_ref TEXT,
    paused INTEGER NOT NULL DEFAULT 0,
    daily_post_cap INTEGER NOT NULL DEFAULT 6,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    publication_id TEXT PRIMARY KEY,
    publication_key TEXT NOT NULL UNIQUE,
    clip_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_post_id TEXT,
    platform_url TEXT,
    policy_version TEXT,
    status TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    published_at_utc TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY (clip_id) REFERENCES clips(clip_id),
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id),
    FOREIGN KEY (account_id) REFERENCES social_accounts(account_id)
);

CREATE TABLE IF NOT EXISTS metric_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    publication_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    source_api TEXT NOT NULL,
    metric_definition TEXT,
    public_views INTEGER,
    api_views INTEGER,
    eligible_views INTEGER,
    approved_views INTEGER,
    likes INTEGER,
    comments INTEGER,
    shares INTEGER,
    saves INTEGER,
    watch_time_sec REAL,
    avg_view_duration_sec REAL,
    retention_pct REAL,
    raw_json TEXT,
    captured_at_utc TEXT NOT NULL,
    FOREIGN KEY (publication_id) REFERENCES publications(publication_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS campaign_submissions (
    submission_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    publication_id TEXT NOT NULL,
    marketplace_submission_id TEXT,
    submitted_url TEXT NOT NULL,
    evidence_json TEXT,
    status TEXT NOT NULL DEFAULT 'submission_pending',
    rejection_reason TEXT,
    submitted_at_utc TEXT,
    decided_at_utc TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id),
    FOREIGN KEY (publication_id) REFERENCES publications(publication_id)
);

CREATE TABLE IF NOT EXISTS payout_records (
    payout_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    submission_id TEXT,
    bucket TEXT NOT NULL CHECK (bucket IN ('estimated', 'approved', 'payout_pending', 'received')),
    amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    fx_rate_to_inr REAL NOT NULL DEFAULT 1.0,
    amount_inr REAL NOT NULL,
    fees_inr REAL NOT NULL DEFAULT 0.0,
    net_amount_inr REAL NOT NULL,
    payment_reference TEXT,
    notes TEXT,
    recorded_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id)
);

CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    audit_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    decision TEXT,
    correlation_id TEXT,
    details_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_registry (
    platform_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    india_eligible TEXT NOT NULL,
    supported_socials_json TEXT NOT NULL,
    payout_rail TEXT,
    free_tier_status TEXT NOT NULL,
    capabilities_json TEXT NOT NULL,
    notes TEXT,
    source_url TEXT,
    last_verified_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    variable_changed TEXT NOT NULL,
    variant_a_clip_id TEXT,
    variant_b_clip_id TEXT,
    hypothesis TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    result_notes TEXT,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id)
);

CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS idx_jobs_campaign ON jobs(campaign_id);
CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id);
CREATE INDEX IF NOT EXISTS idx_clips_sha256 ON clips(output_sha256);
CREATE INDEX IF NOT EXISTS idx_clips_campaign ON clips(campaign_id);
CREATE INDEX IF NOT EXISTS idx_pubs_campaign ON publications(campaign_id);
CREATE INDEX IF NOT EXISTS idx_payouts_bucket ON payout_records(bucket);
"""


class Database:
    """Thread-safe SQLite wrapper enforcing WAL, foreign keys, and redaction."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextlib.contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> int:
        """Create/migrate schema and return active schema version."""
        with self.connect() as conn:
            conn.executescript(_SCHEMA_SQL)
            row = conn.execute(
                "SELECT MAX(version) AS v FROM schema_migrations"
            ).fetchone()
            current = int(row["v"]) if row and row["v"] is not None else 0
            if current < SCHEMA_VERSION:
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at_utc) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now()),
                )
            conn.commit()
        return SCHEMA_VERSION

    def list_tables(self) -> list[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            return [r["name"] for r in rows]

    def integrity_check(self) -> bool:
        with self.connect() as conn:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            return bool(row and row[0] == "ok")

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM system_settings WHERE key = ?", (key,)
            ).fetchone()
            if not row:
                return default
            return json.loads(row["value_json"])

    def set_setting(self, key: str, value: Any) -> None:
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO system_settings (key, value_json, updated_at_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (key, json.dumps(redact_data(value)), now),
            )
            conn.commit()

    def log_audit(
        self,
        actor: str,
        action: str,
        target_type: str = "",
        target_id: str = "",
        decision: str = "",
        details: dict[str, Any] | None = None,
        correlation_id: str = "",
    ) -> int:
        safe_details = redact_data(details or {})
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_events
                    (actor, action, target_type, target_id, decision, correlation_id, details_json, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    actor,
                    action,
                    target_type,
                    target_id,
                    decision,
                    correlation_id,
                    json.dumps(safe_details),
                    utc_now(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def backup_to(self, destination_path: str | Path) -> Path:
        dest = Path(destination_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as src_conn:
            dst_conn = sqlite3.connect(str(dest))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        return dest


def is_kill_switch_active(db: Database) -> bool:
    return bool(db.get_setting("kill_switch", {"active": False}).get("active", False))


def set_kill_switch(db: Database, active: bool, reason: str = "", actor: str = "owner") -> None:
    db.set_setting(
        "kill_switch",
        {"active": bool(active), "reason": reason, "updated_at_utc": utc_now()},
    )
    db.log_audit(
        actor=actor,
        action="kill_switch_engaged" if active else "kill_switch_reset",
        target_type="system",
        target_id="global",
        decision="blocked" if active else "allowed",
        details={"reason": reason},
    )
