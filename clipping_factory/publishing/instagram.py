"""Official Meta Instagram Reels publisher adapter (honest capability gate).

Blocks personal Instagram accounts and never uses browser automation or unofficial endpoints.
"""

from __future__ import annotations

from typing import Any

from .base import PublisherAdapter


class InstagramReelsPublisher(PublisherAdapter):
    platform = "instagram"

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
        privacy: str = "public",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        pub_key = self.build_key(campaign_id, source_id, clip_hash)
        safe, reason = self.ensure_safe_to_publish()
        if not safe:
            return {"ok": False, "blocked": True, "reason": reason, "publication_key": pub_key}

        with self.db.connect() as conn:
            acc = conn.execute(
                "SELECT account_type, auth_status FROM social_accounts WHERE account_id = ?",
                (self.account_id,),
            ).fetchone()

        if not acc:
            return {
                "ok": False,
                "blocked": True,
                "reason": "Instagram account not registered in social_accounts.",
                "publication_key": pub_key,
            }

        if str(acc["account_type"]).lower() not in {"creator", "business"}:
            return {
                "ok": False,
                "blocked": True,
                "reason": "Personal Instagram account cannot publish via official Meta Graph API. Switch to Creator or Business first.",
                "publication_key": pub_key,
            }

        if str(acc["auth_status"]).lower() != "authorized":
            return {
                "ok": False,
                "blocked": True,
                "reason": "Meta OAuth app review/token not yet authorized. No unofficial workaround permitted.",
                "publication_key": pub_key,
            }

        if dry_run:
            pub_id = self.record_publication(
                publication_key=pub_key,
                clip_id=clip_id,
                campaign_id=campaign_id,
                status="dry_run_ready",
            )
            return {
                "ok": True,
                "dry_run": True,
                "publication_id": pub_id,
                "publication_key": pub_key,
                "status": "dry_run_ready",
            }

        return {
            "ok": False,
            "blocked": True,
            "reason": "Live Meta Reels container upload requires a verified reachable HTTPS media URL and approved Meta token.",
            "publication_key": pub_key,
        }
