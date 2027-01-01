"""Official YouTube Data API v3 Shorts publisher adapter (wraps src/youtube_client.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import PublisherAdapter


class YouTubeShortsPublisher(PublisherAdapter):
    platform = "youtube"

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
        pub_key = self.build_key(campaign_id, source_id, clip_hash)
        existing = self.check_existing_publication(pub_key)
        if existing and existing["status"] == "published":
            return {
                "ok": True,
                "skipped_duplicate": True,
                "publication_key": pub_key,
                "platform_post_id": existing["platform_post_id"],
                "platform_url": existing["platform_url"],
            }

        safe, reason = self.ensure_safe_to_publish()
        if not safe:
            return {"ok": False, "blocked": True, "reason": reason, "publication_key": pub_key}

        if not Path(file_path).exists():
            return {"ok": False, "reason": f"Clip file missing: {file_path}", "publication_key": pub_key}

        if dry_run:
            pub_id = self.record_publication(
                publication_key=pub_key,
                clip_id=clip_id,
                campaign_id=campaign_id,
                status="dry_run_ready",
            )
            self.db.log_audit(
                actor="youtube_publisher",
                action="publish_dry_run",
                target_type="publication",
                target_id=pub_id,
                decision="dry_run",
                details={"publication_key": pub_key, "title": title, "privacy": privacy},
            )
            return {
                "ok": True,
                "dry_run": True,
                "publication_id": pub_id,
                "publication_key": pub_key,
                "status": "dry_run_ready",
            }

        # Live upload strictly via official YouTube Data API v3
        try:
            from googleapiclient.http import MediaFileUpload
            from src.youtube_client import get_youtube_service

            yt = get_youtube_service()
            body = {
                "snippet": {
                    "title": title[:100],
                    "description": description[:5000],
                    "tags": (tags or [])[:15],
                    "categoryId": "22",
                },
                "status": {"privacyStatus": privacy},
            }
            media = MediaFileUpload(file_path, mimetype="video/mp4", resumable=True)
            req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
            resp = req.execute()
            vid_id = str(resp.get("id", ""))
            url = f"youtube.com/shorts/{vid_id}" if vid_id else ""
            pub_id = self.record_publication(
                publication_key=pub_key,
                clip_id=clip_id,
                campaign_id=campaign_id,
                status="published",
                platform_post_id=vid_id,
                platform_url=url,
            )
            self.db.log_audit(
                actor="youtube_publisher",
                action="publish_succeeded",
                target_type="publication",
                target_id=pub_id,
                decision="published",
                details={"video_id": vid_id, "privacy": privacy},
            )
            return {
                "ok": True,
                "publication_id": pub_id,
                "publication_key": pub_key,
                "platform_post_id": vid_id,
                "platform_url": url,
                "status": "published",
            }
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            self.record_publication(
                publication_key=pub_key,
                clip_id=clip_id,
                campaign_id=campaign_id,
                status="failed",
                last_error=err,
            )
            return {"ok": False, "publication_key": pub_key, "error": err}
