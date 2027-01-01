"""Dual-workflow pipeline runner connecting existing src/ modules to ClippingFactory v5."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .campaigns import evaluate_campaign_preflight
from .db import Database, utc_now
from .orchestrator import JobOrchestrator
from .qc import evaluate_clip_qc, inspect_media
from .security import compute_sha256_file


def process_ready_made_clip(
    db: Database,
    *,
    campaign_id: str,
    file_path: str | Path,
    source_url: str = "",
    permission_evidence: str = "",
    caption_text: str = "",
    tags: list[str] | None = None,
    transforms_applied: list[str] | None = None,
    dry_run: bool = True,
    check_decode: bool = True,
) -> dict[str, Any]:
    """Workflow A (Section 18.1): intake -> permission -> inspect -> QC -> compliance -> ready_to_publish.

    Never enters long-form transcription or clipping stages.
    """
    src_path = Path(file_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Ready-made clip not found: {src_path}")

    orch = JobOrchestrator(db)
    preflight = evaluate_campaign_preflight(db, campaign_id)
    if not preflight["eligible"]:
        return {
            "ok": False,
            "stage": "permission_check",
            "status": preflight["status"],
            "reasons": preflight["reasons"],
        }

    file_hash = compute_sha256_file(src_path)
    source_id = f"src_{uuid.uuid4().hex[:12]}"
    orch.register_source(
        source_id=source_id,
        campaign_id=campaign_id,
        asset_kind="ready_made_clip",
        local_path=str(src_path),
        source_url=source_url,
        file_sha256=file_hash,
        permission_evidence=permission_evidence or "campaign_verified",
    )

    job = orch.enqueue_job(
        campaign_id=campaign_id,
        source_id=source_id,
        workflow="ready_made_clips",
        dry_run=dry_run,
    )
    jid = job["job_id"]
    orch.transition(jid, "permission_check")
    orch.transition(jid, "queued")
    orch.transition(jid, "inspecting")

    media = inspect_media(src_path)
    if not media.get("ok"):
        orch.record_failure(jid, media.get("error", "inspect_failed"))
        return {"ok": False, "job_id": jid, "stage": "inspecting", "error": media.get("error")}

    with db.connect() as conn:
        rule = conn.execute(
            "SELECT * FROM campaign_rules WHERE campaign_id = ? ORDER BY created_at_utc DESC LIMIT 1",
            (campaign_id,),
        ).fetchone()
    min_dur = float(rule["min_duration_sec"]) if rule else 15.0
    max_dur = float(rule["max_duration_sec"]) if rule else 60.0
    req_tags = json.loads(rule["required_tags_json"]) if rule else []
    req_disc = rule["required_disclosure"] or "" if rule else ""
    allowed_tx = json.loads(rule["allowed_transformations_json"]) if rule else []

    orch.transition(jid, "quality_check")
    qc = evaluate_clip_qc(
        file_path=src_path,
        db=db,
        campaign_id=campaign_id,
        min_duration_sec=min_dur,
        max_duration_sec=max_dur,
        caption_text=caption_text,
        tags=tags,
        required_tags=req_tags,
        required_disclosure=req_disc,
        origin_workflow="ready_made_clips",
        transforms_applied=transforms_applied,
        allowed_transformations=allowed_tx,
        check_decode=check_decode,
    )

    clip_id = f"clip_{uuid.uuid4().hex[:12]}"
    qc_id = f"qc_{uuid.uuid4().hex[:12]}"
    now = utc_now()
    clip_status = "quality_passed" if qc["passed"] else "qc_failed"

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO clips (
                clip_id, job_id, campaign_id, source_id, origin_workflow, output_path,
                output_sha256, duration_sec, width, height, edit_recipe_json,
                originality_and_monetization_risk, status, created_at_utc
            ) VALUES (?, ?, ?, ?, 'ready_made_clips', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clip_id,
                jid,
                campaign_id,
                source_id,
                str(src_path),
                file_hash,
                media.get("duration_sec"),
                media.get("width"),
                media.get("height"),
                json.dumps({"transforms_applied": transforms_applied or []}),
                qc.get("compliance_checks", {}).get("originality_and_monetization_risk", "high"),
                clip_status,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO quality_results (
                qc_id, clip_id, passed, technical_checks_json, compliance_checks_json,
                failures_json, warnings_json, checked_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                qc_id,
                clip_id,
                1 if qc["passed"] else 0,
                json.dumps(qc["technical_checks"]),
                json.dumps(qc["compliance_checks"]),
                json.dumps(qc["failures"]),
                json.dumps(qc["warnings"]),
                now,
            ),
        )

    if not qc["passed"]:
        orch.transition(jid, "needs_owner_review", reason="; ".join(qc["failures"]))
        return {
            "ok": False,
            "job_id": jid,
            "clip_id": clip_id,
            "stage": "quality_check",
            "failures": qc["failures"],
            "warnings": qc["warnings"],
        }

    orch.transition(jid, "compliance_check")
    orch.transition(jid, "ready_to_publish")
    return {
        "ok": True,
        "job_id": jid,
        "source_id": source_id,
        "clip_id": clip_id,
        "qc_id": qc_id,
        "output_sha256": file_hash,
        "state": "ready_to_publish",
        "warnings": qc["warnings"],
    }


def run_long_form_source_pipeline(
    db: Database,
    *,
    campaign_id: str,
    source_path: str | Path,
    source_url: str = "",
    permission_evidence: str = "",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Workflow B (Section 18.2): route authorized long-form video through existing src/ engines.

    Loads faster-whisper/src modules lazily so 4 GB VRAM sequential policy is preserved.
    """
    src_path = Path(source_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Long-form source not found: {src_path}")

    preflight = evaluate_campaign_preflight(db, campaign_id)
    if not preflight["eligible"]:
        return {
            "ok": False,
            "stage": "permission_check",
            "status": preflight["status"],
            "reasons": preflight["reasons"],
        }

    orch = JobOrchestrator(db)
    source_id = f"src_{uuid.uuid4().hex[:12]}"
    orch.register_source(
        source_id=source_id,
        campaign_id=campaign_id,
        asset_kind="long_form_source",
        local_path=str(src_path),
        source_url=source_url,
        file_sha256=compute_sha256_file(src_path),
        permission_evidence=permission_evidence or "campaign_verified",
    )
    job = orch.enqueue_job(
        campaign_id=campaign_id,
        source_id=source_id,
        workflow="long_form_source",
        dry_run=dry_run,
    )
    jid = job["job_id"]
    orch.transition(jid, "permission_check")
    orch.transition(jid, "queued")
    orch.transition(jid, "inspecting")

    media = inspect_media(src_path)
    if not media.get("ok"):
        orch.record_failure(jid, media.get("error", "inspect_failed"))
        return {"ok": False, "job_id": jid, "stage": "inspecting", "error": media.get("error")}

    try:
        from src.config import load_config
        from src.hook_scorer import select_best_clips
        from src.transcriber import transcribe_video

        cfg = load_config()
        orch.transition(jid, "transcribing")
        transcript = transcribe_video(str(src_path), cfg)

        transcript_id = f"tr_{uuid.uuid4().hex[:12]}"
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO transcripts (
                    transcript_id, source_id, language, engine, model_name, text, segments_json, created_at_utc
                ) VALUES (?, ?, ?, 'faster-whisper', ?, ?, ?, ?)
                """,
                (
                    transcript_id,
                    source_id,
                    str(transcript.get("language", "unknown")),
                    str(cfg.get("whisper", {}).get("model_size", "small")),
                    str(transcript.get("text", "")),
                    json.dumps(transcript.get("segments", [])),
                    utc_now(),
                ),
            )

        orch.transition(jid, "analysing")
        orch.transition(jid, "selecting")
        candidates = select_best_clips(transcript, cfg)
        for cand in candidates:
            with db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO clip_candidates (
                        candidate_id, job_id, source_id, start_sec, end_sec,
                        hook_text, rationale, score, status, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?)
                    """,
                    (
                        f"cand_{uuid.uuid4().hex[:12]}",
                        jid,
                        source_id,
                        float(cand.get("start", 0.0)),
                        float(cand.get("end", 0.0)),
                        str(cand.get("hook", cand.get("title", ""))),
                        str(cand.get("reason", "")),
                        float(cand.get("score", 0.0)),
                        utc_now(),
                    ),
                )
        return {
            "ok": True,
            "job_id": jid,
            "source_id": source_id,
            "transcript_id": transcript_id,
            "candidate_count": len(candidates),
            "state": orch.get_job(jid)["state"],
        }
    except Exception as exc:
        orch.record_failure(jid, f"{type(exc).__name__}: {exc}")
        return {"ok": False, "job_id": jid, "error": f"{type(exc).__name__}: {exc}"}
