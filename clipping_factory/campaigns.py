"""Campaign manager, dual-asset workflow intake, preflight gates, and profitability ranking."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from .db import Database, utc_now
from .security import compute_sha256_text

SUPPORTED_SOCIAL_PLATFORMS = {"youtube", "instagram"}
VALID_ASSET_MODES = {"ready_made_clips", "long_form_source", "both", "unclear"}


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    val = ts.strip()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def create_campaign(
    db: Database,
    *,
    campaign_id: str,
    platform: str,
    owner: str,
    title: str,
    asset_mode: str,
    brief_snapshot: str,
    permission_evidence: str,
    india_eligible: bool,
    allowed_platforms: list[str],
    allowed_transformations: list[str] | None = None,
    required_tags: list[str] | None = None,
    required_disclosure: str = "",
    payout_rate_per_1k_inr: float = 0.0,
    payout_cap_inr: float | None = None,
    budget_remaining_inr: float | None = None,
    joining_fee_inr: float = 0.0,
    min_withdrawal_inr: float = 0.0,
    payout_method: str = "",
    min_duration_sec: float = 15.0,
    max_duration_sec: float = 60.0,
    daily_post_cap: int = 3,
    permission_expires_at_utc: str | None = None,
    ends_at_utc: str | None = None,
    originality_plan: str = "",
    takedown_contact: str = "",
    source_url: str = "",
) -> dict[str, Any]:
    if asset_mode not in VALID_ASSET_MODES:
        raise ValueError(f"Invalid asset_mode: {asset_mode}")

    now = utc_now()
    brief_hash = compute_sha256_text(brief_snapshot or "")
    status = "needs_owner_review" if (asset_mode == "unclear" or not permission_evidence.strip()) else "draft"

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO campaigns (
                campaign_id, platform, owner, title, source_url, asset_mode, status,
                brief_snapshot, brief_hash, permission_evidence, permission_expires_at_utc,
                ends_at_utc, budget_remaining_inr, joining_fee_inr, india_eligible,
                payout_rate_per_1k_inr, payout_cap_inr, min_withdrawal_inr, payout_method,
                originality_plan, takedown_contact, created_at_utc, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                campaign_id,
                platform,
                owner,
                title,
                source_url,
                asset_mode,
                status,
                brief_snapshot,
                brief_hash,
                permission_evidence,
                permission_expires_at_utc,
                ends_at_utc,
                budget_remaining_inr,
                joining_fee_inr,
                1 if india_eligible else 0,
                payout_rate_per_1k_inr,
                payout_cap_inr,
                min_withdrawal_inr,
                payout_method,
                originality_plan,
                takedown_contact,
                now,
                now,
            ),
        )
        rule_id = f"rule_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO campaign_rules (
                rule_id, campaign_id, allowed_platforms_json, allowed_transformations_json,
                required_tags_json, required_disclosure, required_branding, prohibited_content_json,
                min_duration_sec, max_duration_sec, daily_post_cap, territory, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rule_id,
                campaign_id,
                json.dumps([p.lower() for p in allowed_platforms]),
                json.dumps([t.lower() for t in (allowed_transformations or [])]),
                json.dumps(required_tags or []),
                required_disclosure,
                "",
                json.dumps([]),
                min_duration_sec,
                max_duration_sec,
                daily_post_cap,
                "IN",
                now,
            ),
        )
        conn.commit()

    db.log_audit(
        actor="campaign_manager",
        action="campaign_created",
        target_type="campaign",
        target_id=campaign_id,
        decision=status,
        details={"platform": platform, "asset_mode": asset_mode, "brief_hash": brief_hash},
    )
    return {"campaign_id": campaign_id, "status": status, "brief_hash": brief_hash, "rule_id": rule_id}


def evaluate_campaign_preflight(db: Database, campaign_id: str, now_utc: datetime | None = None) -> dict[str, Any]:
    """Deterministic preflight gate implementing Sections 5, 13.F, 14.A, and 18.3."""
    now = now_utc or datetime.now(timezone.utc)
    with db.connect() as conn:
        camp = conn.execute("SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
        rule = conn.execute(
            "SELECT * FROM campaign_rules WHERE campaign_id = ? ORDER BY created_at_utc DESC LIMIT 1",
            (campaign_id,),
        ).fetchone()

    if not camp:
        return {"eligible": False, "status": "not_found", "reasons": ["Campaign not found."]}

    reasons: list[str] = []
    warnings: list[str] = []

    if camp["asset_mode"] == "unclear":
        reasons.append("asset_mode is unclear; mark needs_owner_review.")
    if not (camp["permission_evidence"] or "").strip():
        reasons.append("Missing written source-media permission evidence.")
    if not camp["india_eligible"]:
        reasons.append("Campaign does not confirm India-view eligibility.")
    if float(camp["joining_fee_inr"] or 0.0) > 0.0:
        reasons.append("Joining/subscription fee violates strict Rs 0 budget policy.")
    if camp["budget_remaining_inr"] is not None and float(camp["budget_remaining_inr"]) <= 0.0:
        reasons.append("Campaign remaining budget is empty.")

    perm_exp = _parse_iso(camp["permission_expires_at_utc"])
    if perm_exp and perm_exp <= now:
        reasons.append("Source-media permission has expired.")

    camp_end = _parse_iso(camp["ends_at_utc"])
    if camp_end and camp_end <= now:
        reasons.append("Campaign end date has passed.")

    if not rule:
        reasons.append("Missing campaign_rules record.")
    else:
        allowed = set(json.loads(rule["allowed_platforms_json"]))
        if not (allowed & SUPPORTED_SOCIAL_PLATFORMS):
            reasons.append("No supported destination platform (youtube/instagram).")

    if not (camp["payout_method"] or "").strip():
        warnings.append("Payout method not yet recorded.")
    if not (camp["originality_plan"] or "").strip():
        warnings.append("No originality/monetization plan recorded (distinguish from campaign eligibility).")

    eligible = len(reasons) == 0
    return {
        "eligible": eligible,
        "status": "eligible" if eligible else "needs_owner_review" if camp["asset_mode"] == "unclear" else "rejected",
        "campaign_id": campaign_id,
        "asset_mode": camp["asset_mode"],
        "reasons": reasons,
        "warnings": warnings,
    }


def score_campaign(
    *,
    payout_rate_per_1k_inr: float,
    budget_remaining_inr: float,
    approval_rate: float = 0.7,
    payout_reliability: float = 0.8,
    effort_hours_per_clip: float = 1.0,
) -> float:
    """Rank campaigns by expected net efficiency — never CPM alone (Section 12)."""
    if payout_rate_per_1k_inr <= 0 or budget_remaining_inr <= 0:
        return 0.0
    budget_factor = min(budget_remaining_inr / 10000.0, 2.0)
    effort_divisor = max(effort_hours_per_clip, 0.25)
    raw = (payout_rate_per_1k_inr * approval_rate * payout_reliability * (0.5 + 0.5 * budget_factor)) / effort_divisor
    return round(raw, 2)
