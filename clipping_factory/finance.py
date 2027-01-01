"""Financial reconciliation ledger and analytics snapshot helpers (Sections 14.E & 17.1)."""

from __future__ import annotations

import csv
import json
import uuid
from pathlib import Path
from typing import Any

from .db import Database, utc_now

VALID_BUCKETS = ("estimated", "approved", "payout_pending", "received")


def record_payout_entry(
    db: Database,
    *,
    campaign_id: str,
    bucket: str,
    amount: float,
    currency: str = "INR",
    fx_rate_to_inr: float = 1.0,
    fees_inr: float = 0.0,
    submission_id: str | None = None,
    payment_reference: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Record a ledger entry while strictly separating estimated vs approved vs received."""
    if bucket not in VALID_BUCKETS:
        raise ValueError(f"Invalid ledger bucket: {bucket}")
    if amount < 0:
        raise ValueError("Amount cannot be negative.")
    if fx_rate_to_inr <= 0:
        raise ValueError("fx_rate_to_inr must be positive.")

    amount_inr = round(amount * fx_rate_to_inr, 2)
    net_amount_inr = round(max(0.0, amount_inr - fees_inr), 2)
    payout_id = f"pay_{uuid.uuid4().hex[:12]}"
    now = utc_now()

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO payout_records (
                payout_id, campaign_id, submission_id, bucket, amount, currency,
                fx_rate_to_inr, amount_inr, fees_inr, net_amount_inr,
                payment_reference, notes, recorded_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payout_id,
                campaign_id,
                submission_id,
                bucket,
                amount,
                currency.upper(),
                fx_rate_to_inr,
                amount_inr,
                fees_inr,
                net_amount_inr,
                payment_reference,
                notes,
                now,
            ),
        )
        conn.commit()

    db.log_audit(
        actor="finance_ledger",
        action="payout_entry_recorded",
        target_type="payout_record",
        target_id=payout_id,
        decision=bucket,
        details={"campaign_id": campaign_id, "currency": currency.upper(), "net_amount_inr": net_amount_inr},
    )
    return {
        "payout_id": payout_id,
        "bucket": bucket,
        "amount_inr": amount_inr,
        "fees_inr": fees_inr,
        "net_amount_inr": net_amount_inr,
    }


def get_financial_summary(db: Database, campaign_id: str | None = None) -> dict[str, float]:
    """Return strictly separated totals in INR — never conflating estimates with received cash."""
    totals = {b: 0.0 for b in VALID_BUCKETS}
    totals["total_fees_inr"] = 0.0
    query = "SELECT bucket, SUM(net_amount_inr) AS net_sum, SUM(fees_inr) AS fee_sum FROM payout_records"
    params: tuple[Any, ...] = ()
    if campaign_id:
        query += " WHERE campaign_id = ?"
        params = (campaign_id,)
    query += " GROUP BY bucket"

    with db.connect() as conn:
        rows = conn.execute(query, params).fetchall()
    for r in rows:
        totals[r["bucket"]] = round(float(r["net_sum"] or 0.0), 2)
        totals["total_fees_inr"] = round(totals["total_fees_inr"] + float(r["fee_sum"] or 0.0), 2)
    return totals


def export_ledger(db: Database, output_dir: str | Path) -> dict[str, str]:
    """Export payout ledger to JSON and CSV reports."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM payout_records ORDER BY recorded_at_utc ASC").fetchall()]

    json_path = out / "financial_ledger.json"
    json_path.write_text(
        json.dumps({"summary_inr": get_financial_summary(db), "entries": rows}, indent=2),
        encoding="utf-8",
    )

    csv_path = out / "financial_ledger.csv"
    fieldnames = [
        "payout_id",
        "campaign_id",
        "submission_id",
        "bucket",
        "amount",
        "currency",
        "fx_rate_to_inr",
        "amount_inr",
        "fees_inr",
        "net_amount_inr",
        "payment_reference",
        "recorded_at_utc",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    return {"json": str(json_path), "csv": str(csv_path)}
