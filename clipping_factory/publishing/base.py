"""Base publishing adapter enforcing idempotency, kill switch, and dry-run safety."""

from __future__ import annotations

import abc
import uuid
from typing import Any

from ..db import Database, is_kill_switch_active, utc_now
from ..security import make_publication_key


class PublisherAdapter(abc.ABC):
    platform: str
    policy_version: str = "2027-01-01"

    def __init__(self, db: Database, account_id: str) -> None:
        self.db = db
        self.account_id = account_id

    def check_existing_publication(self, publication_key: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM publications WHERE publication_key = ?", (publication_key,)
            ).fetchone()
        return dict(row) if row else None

    def ensure_safe_to_publish(self) -> tuple[bool, str]:
        if is_kill_switch_active(self.db):
            return False, "Global kill switch is active."
        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT paused, auth_status FROM social_accounts WHERE account_id = ?",
                (self.account_id,),
            ).fetchone()
        if acc and acc["paused"]:
            return False, f"Social account {self.account_id} is paused."
        return True, "ok"

    def record_publication(
        self,
        *,
        publication_key: str,
        clip_id: str,
        campaign_id: str,
        status: str,
        platform_post_id: str = "",
        platform_url: str = "",
        last_error: str = "",
    ) -> str:
        pub_id = f"pub_{uuid.uuid4().hex[:12]}"
        now = utc_now()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO publications (
                    publication_id, publication_key, clip_id, campaign_id, account_id,
                    platform, platform_post_id, platform_url, policy_version, status,
                    attempt_count, last_error, published_at_utc, created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(publication_key) DO UPDATE SET
                    status = excluded.status,
                    platform_post_id = excluded.platform_post_id,
                    platform_url = excluded.platform_url,
                    attempt_count = publications.attempt_count + 1,
                    last_error = excluded.last_error,
                    published_at_utc = COALESCE(excluded.published_at_utc, publications.published_at_utc),
                    updated_at_utc = excluded.updated_at_utc
                """,
                (
                    pub_id,
                    publication_key,
                    clip_id,
                    campaign_id,
                    self.account_id,
                    self.platform,
                    platform_post_id,
                    platform_url,
                    self.policy_version,
                    status,
                    last_error,
                    now if status == "published" else None,
                    now,
                    now,
                ),
            )
        return pub_id

    def build_key(self, campaign_id: str, source_id: str, clip_hash: str) -> str:
        return make_publication_key(campaign_id, source_id, clip_hash, self.account_id, self.platform)

    @abc.abstractmethod
    def publish_clip(
        self,
        *,
        clip_id: str,
        campaign_id: str,
        source_id: str,
        clip_hash: str,
        file_path: str,
        title: str,
        description: str,
        tags: list[str] | None = None,
        privacy: str = "private",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        raise NotImplementedError
