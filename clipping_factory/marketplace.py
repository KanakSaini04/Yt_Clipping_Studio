"""India-first clipping marketplace registry and connector contract (Sections 12-13)."""

from __future__ import annotations

import abc
import json
from typing import Any

from .db import Database

CAPABILITY_KEYS = (
    "campaign_discovery_api",
    "campaign_details_api",
    "asset_access_api",
    "eligibility_api",
    "clip_submission_api",
    "approval_status_api",
    "metrics_api",
    "payout_status_api",
    "official_unattended_automation_permission",
)

VALID_CAPABILITY_STATUSES = {
    "documented_and_authorized",
    "written_partner_access",
    "manual_only",
    "unsupported",
    "unverified",
}


def _manual_caps(override: dict[str, str] | None = None) -> dict[str, str]:
    caps = {k: "unverified" for k in CAPABILITY_KEYS}
    caps["official_unattended_automation_permission"] = "unverified"
    if override:
        caps.update(override)
    return caps


INDIA_MARKETPLACE_SEED: list[dict[str, Any]] = [
    {
        "platform_id": "strmly",
        "name": "STRMLY",
        "category": "india_first",
        "priority": "A1",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI (weekly)",
        "free_tier_status": "free",
        "capabilities": _manual_caps({"campaign_discovery_api": "manual_only"}),
        "notes": "Largest India-specific network claim reviewed; API inquiry required.",
        "source_url": "strmly.com/clippers",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "cluvi",
        "name": "Cluvi",
        "category": "india_first",
        "priority": "A1",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "check_in_account",
        "free_tier_status": "free",
        "capabilities": _manual_caps({"campaign_discovery_api": "manual_only"}),
        "notes": "18+; FAQ says creator campaign APIs are not documented.",
        "source_url": "www.cluvi.io/faqs",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "indclipping",
        "name": "INDclipping",
        "category": "india_first",
        "priority": "A1",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube", "facebook"],
        "payout_rail": "UPI/bank (Rs 500 min advertised)",
        "free_tier_status": "free",
        "capabilities": _manual_caps({"campaign_discovery_api": "manual_only"}),
        "notes": "Uses internal IG/YT APIs for verification; no public external creator API verified.",
        "source_url": "www.indclipping.com",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "plancks",
        "name": "Plancks",
        "category": "india_first",
        "priority": "A1",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI (weekly Saturday)",
        "free_tier_status": "free",
        "capabilities": _manual_caps({"campaign_discovery_api": "manual_only"}),
        "notes": "Requires Instagram Professional/Creator account or YouTube channel.",
        "source_url": "plancks.in/clippers",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "klipp_in",
        "name": "Klipp.in",
        "category": "india_first",
        "priority": "A2",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "verify_at_registration",
        "free_tier_status": "free",
        "capabilities": _manual_caps(),
        "notes": "India-focused creator campaign marketplace; no external API verified.",
        "source_url": "www.klipp.in",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "clipbuzz",
        "name": "ClipBuzz",
        "category": "india_first",
        "priority": "A2",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI wallet",
        "free_tier_status": "free",
        "capabilities": _manual_caps(),
        "notes": "Separate service from Clipbait; no external API verified.",
        "source_url": "clipbuzz.ai/creators",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "halchal",
        "name": "Halchal",
        "category": "india_first",
        "priority": "A2",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube", "x"],
        "payout_rail": "UPI/bank",
        "free_tier_status": "unverified",
        "capabilities": _manual_caps(),
        "notes": "Regional-language and state-focused clipping campaigns.",
        "source_url": "rupees.com/guides/clipping-platforms-india",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "musubi",
        "name": "Musubi",
        "category": "india_first",
        "priority": "A2",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI",
        "free_tier_status": "unverified",
        "capabilities": _manual_caps(),
        "notes": "Verify live campaign availability and rates before use.",
        "source_url": "rupees.com/guides/clipping-platforms-india",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "rupees_clipping",
        "name": "Rupees Clipping",
        "category": "india_first",
        "priority": "A2",
        "india_eligible": "yes",
        "supported_socials": ["instagram"],
        "payout_rail": "bank transfer",
        "free_tier_status": "free_application",
        "capabilities": _manual_caps(),
        "notes": "Application-based film/OTT/music/podcast campaigns.",
        "source_url": "clipping.rupees.com",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "clipraft",
        "name": "ClipRaft",
        "category": "india_first",
        "priority": "A3",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI/bank",
        "free_tier_status": "paid_tier_detected_rs99_mo",
        "capabilities": _manual_caps(),
        "notes": "Free tier only under strict Rs 0 budget rule; full Discover advertises Rs 99/month.",
        "source_url": "www.clipraft.in",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "reachr",
        "name": "Reachr",
        "category": "india_first",
        "priority": "A3",
        "india_eligible": "yes",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "UPI/bank",
        "free_tier_status": "waitlist",
        "capabilities": _manual_caps(),
        "notes": "Early access limited; waitlist only.",
        "source_url": "www.reachr.in",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "content_rewards",
        "name": "Content Rewards",
        "category": "international",
        "priority": "B1",
        "india_eligible": "campaign_specific",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "Whop (verify India method)",
        "free_tier_status": "free",
        "capabilities": _manual_caps(),
        "notes": "International marketplace; verify India-view rate on every campaign.",
        "source_url": "contentrewards.com/articles/clipping-campaigns-india",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "clipbait",
        "name": "Clipbait",
        "category": "international",
        "priority": "B2",
        "india_eligible": "unverified",
        "supported_socials": ["instagram", "youtube"],
        "payout_rail": "unverified",
        "free_tier_status": "unverified",
        "capabilities": _manual_caps(
            {
                "campaign_discovery_api": "unverified",
                "clip_submission_api": "unverified",
                "metrics_api": "unverified",
            }
        ),
        "notes": "Separate non-Indian platform with documented Creator API; confirm India eligibility first.",
        "source_url": "docs.clipbait.ai",
        "last_verified_date": "2027-01-01",
    },
    {
        "platform_id": "tiktok_one",
        "name": "TikTok One",
        "category": "excluded",
        "priority": "EXCLUDED",
        "india_eligible": "no",
        "supported_socials": ["tiktok"],
        "payout_rail": "n/a",
        "free_tier_status": "excluded",
        "capabilities": {k: "unsupported" for k in CAPABILITY_KEYS},
        "notes": "Excluded from India clipper workflow (TikTok unavailable for normal use in India).",
        "source_url": "",
        "last_verified_date": "2027-01-01",
    },
]


def seed_platform_registry(db: Database) -> int:
    """Upsert researched India-first and international marketplace records."""
    with db.connect() as conn:
        for item in INDIA_MARKETPLACE_SEED:
            conn.execute(
                """
                INSERT INTO platform_registry
                    (platform_id, name, category, priority, india_eligible, supported_socials_json,
                     payout_rail, free_tier_status, capabilities_json, notes, source_url, last_verified_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform_id) DO UPDATE SET
                    name = excluded.name,
                    category = excluded.category,
                    priority = excluded.priority,
                    india_eligible = excluded.india_eligible,
                    supported_socials_json = excluded.supported_socials_json,
                    payout_rail = excluded.payout_rail,
                    free_tier_status = excluded.free_tier_status,
                    capabilities_json = excluded.capabilities_json,
                    notes = excluded.notes,
                    source_url = excluded.source_url,
                    last_verified_date = excluded.last_verified_date
                """,
                (
                    item["platform_id"],
                    item["name"],
                    item["category"],
                    item["priority"],
                    item["india_eligible"],
                    json.dumps(item["supported_socials"]),
                    item["payout_rail"],
                    item["free_tier_status"],
                    json.dumps(item["capabilities"]),
                    item["notes"],
                    item["source_url"],
                    item["last_verified_date"],
                ),
            )
        conn.commit()
    return len(INDIA_MARKETPLACE_SEED)


def list_registered_platforms(db: Database, include_excluded: bool = True) -> list[dict[str, Any]]:
    query = "SELECT * FROM platform_registry"
    if not include_excluded:
        query += " WHERE category != 'excluded'"
    query += " ORDER BY priority, name"
    with db.connect() as conn:
        rows = conn.execute(query).fetchall()
    result = []
    for r in rows:
        result.append(
            {
                "platform_id": r["platform_id"],
                "name": r["name"],
                "category": r["category"],
                "priority": r["priority"],
                "india_eligible": r["india_eligible"],
                "supported_socials": json.loads(r["supported_socials_json"]),
                "payout_rail": r["payout_rail"],
                "free_tier_status": r["free_tier_status"],
                "capabilities": json.loads(r["capabilities_json"]),
                "notes": r["notes"],
                "source_url": r["source_url"],
                "last_verified_date": r["last_verified_date"],
            }
        )
    return result


class CampaignConnector(abc.ABC):
    """Common connector contract defined in Master Plan Section 12."""

    platform_id: str

    @abc.abstractmethod
    def list_campaigns(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_campaign_details(self, campaign_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def validate_eligibility(self, campaign_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_authorized_assets(self, campaign_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abc.abstractmethod
    def submit_clip(self, campaign_id: str, published_url: str, evidence: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_submission_status(self, submission_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_metrics(self, submission_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_payout_status(self, campaign_id: str) -> dict[str, Any]:
        raise NotImplementedError


class ManualCampaignConnector(CampaignConnector):
    """Truthful fallback connector for marketplaces without a verified external API."""

    def __init__(self, platform_id: str, db: Database) -> None:
        self.platform_id = platform_id
        self.db = db

    def _unsupported(self, operation: str) -> dict[str, Any]:
        return {
            "ok": False,
            "mode": "manual_only",
            "platform_id": self.platform_id,
            "operation": operation,
            "reason": f"No verified public external API for {self.platform_id}.{operation}. Use manual intake/submission.",
        }

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT campaign_id, title, asset_mode, status, budget_remaining_inr FROM campaigns WHERE platform = ?",
                (self.platform_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_campaign_details(self, campaign_id: str) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)
            ).fetchone()
        return dict(row) if row else self._unsupported("get_campaign_details")

    def validate_eligibility(self, campaign_id: str) -> dict[str, Any]:
        from .campaigns import evaluate_campaign_preflight

        return evaluate_campaign_preflight(self.db, campaign_id)

    def get_authorized_assets(self, campaign_id: str) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM source_assets WHERE campaign_id = ? AND takedown_status = 'active'",
                (campaign_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def submit_clip(self, campaign_id: str, published_url: str, evidence: dict[str, Any]) -> dict[str, Any]:
        return self._unsupported("submit_clip")

    def get_submission_status(self, submission_id: str) -> dict[str, Any]:
        return self._unsupported("get_submission_status")

    def get_metrics(self, submission_id: str) -> dict[str, Any]:
        return self._unsupported("metrics_api")

    def get_payout_status(self, campaign_id: str) -> dict[str, Any]:
        return self._unsupported("payout_status_api")
