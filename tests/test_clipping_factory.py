"""Automated test suite for ClippingFactory v5 core runtime.

Covers SQLite schema & backup, secret redaction, idempotency, kill switch,
India marketplace registry, campaign preflight, dual-asset workflow routing,
bounded retries & crash recovery, deterministic FFmpeg QC, and financial ledger.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clipping_factory.campaigns import (
    create_campaign,
    evaluate_campaign_preflight,
    score_campaign,
)
from clipping_factory.db import Database, is_kill_switch_active, set_kill_switch
from clipping_factory.finance import export_ledger, get_financial_summary, record_payout_entry
from clipping_factory.hardware import run_health_check
from clipping_factory.marketplace import (
    ManualCampaignConnector,
    list_registered_platforms,
    seed_platform_registry,
)
from clipping_factory.orchestrator import JobOrchestrator
from clipping_factory.qc import evaluate_clip_qc
from clipping_factory.security import (
    compute_sha256_file,
    make_publication_key,
    redact_data,
    redact_text,
)


def _generate_synthetic_video(out_path: Path, width: int = 720, height: int = 1280, duration: int = 18, with_audio: bool = True) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=navy:s={width}x{height}:d={duration}:r=30",
    ]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac", "-shortest"]
    cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg fixture generation failed: {res.stderr}")


class TestClippingFactoryV5(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.db_path = self.tmp_dir / "test_cf.db"
        self.db = Database(self.db_path)
        self.db.initialize()
        seed_platform_registry(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_schema_tables_and_backup_restore(self) -> None:
        tables = set(self.db.list_tables())
        required = {
            "campaigns",
            "campaign_rules",
            "source_assets",
            "jobs",
            "job_events",
            "transcripts",
            "clip_candidates",
            "clips",
            "quality_results",
            "social_accounts",
            "publications",
            "metric_snapshots",
            "campaign_submissions",
            "payout_records",
            "system_settings",
            "audit_events",
            "platform_registry",
            "experiments",
        }
        self.assertTrue(required.issubset(tables), f"Missing tables: {required - tables}")
        self.assertTrue(self.db.integrity_check())

        backup_path = self.tmp_dir / "backup.db"
        self.db.backup_to(backup_path)
        self.assertTrue(Database(backup_path).integrity_check())

    def test_secret_redaction_and_idempotency_key(self) -> None:
        raw = "Authorization: Bearer my_secret_jwt_123 api_key=AIzaSyFakeKey123456789012345"
        redacted = redact_text(raw)
        self.assertNotIn("my_secret_jwt_123", redacted)
        self.assertNotIn("AIzaSyFakeKey123456789012345", redacted)
        self.assertIn("[REDACTED]", redacted)

        nested = redact_data({"token": "abc", "nested": {"password": "xyz", "ok": "hello"}})
        self.assertEqual(nested["token"], "[REDACTED]")
        self.assertEqual(nested["nested"]["password"], "[REDACTED]")
        self.assertEqual(nested["nested"]["ok"], "hello")

        k1 = make_publication_key("cmp1", "src1", "hashA", "acc1", "youtube")
        k2 = make_publication_key("CMP1", "src1", "hasha", "acc1", "YouTube")
        k3 = make_publication_key("cmp1", "src1", "hashB", "acc1", "youtube")
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)

    def test_india_marketplace_registry_and_manual_connector(self) -> None:
        all_p = list_registered_platforms(self.db, include_excluded=True)
        active_p = list_registered_platforms(self.db, include_excluded=False)
        ids = {p["platform_id"] for p in all_p}
        self.assertIn("strmly", ids)
        self.assertIn("cluvi", ids)
        self.assertIn("indclipping", ids)
        self.assertIn("plancks", ids)
        self.assertIn("tiktok_one", ids)
        self.assertEqual(len(all_p) - 1, len(active_p))

        conn = ManualCampaignConnector("strmly", self.db)
        sub = conn.submit_clip("cmp_1", "https://youtube.com/shorts/demo", {})
        self.assertFalse(sub["ok"])
        self.assertEqual(sub["mode"], "manual_only")

    def test_campaign_preflight_and_profitability(self) -> None:
        future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

        create_campaign(
            self.db,
            campaign_id="cmp_ok",
            platform="strmly",
            owner="DemoBrand",
            title="Valid Campaign",
            asset_mode="long_form_source",
            brief_snapshot="Allowed clips 15-60s on YT/IG.",
            permission_evidence="Signed brief v1",
            india_eligible=True,
            allowed_platforms=["youtube", "instagram"],
            payout_rate_per_1k_inr=50.0,
            budget_remaining_inr=25000.0,
            payout_method="UPI",
            permission_expires_at_utc=future,
            ends_at_utc=future,
        )
        ok_res = evaluate_campaign_preflight(self.db, "cmp_ok")
        self.assertTrue(ok_res["eligible"])

        create_campaign(
            self.db,
            campaign_id="cmp_bad",
            platform="clipraft",
            owner="FeeBrand",
            title="Bad Campaign",
            asset_mode="unclear",
            brief_snapshot="",
            permission_evidence="",
            india_eligible=False,
            allowed_platforms=["tiktok"],
            joining_fee_inr=99.0,
            budget_remaining_inr=0.0,
            permission_expires_at_utc=past,
        )
        bad_res = evaluate_campaign_preflight(self.db, "cmp_bad")
        self.assertFalse(bad_res["eligible"])
        self.assertEqual(bad_res["status"], "needs_owner_review")
        self.assertGreaterEqual(len(bad_res["reasons"]), 5)

        s_high = score_campaign(payout_rate_per_1k_inr=60, budget_remaining_inr=20000, approval_rate=0.9)
        s_low = score_campaign(payout_rate_per_1k_inr=60, budget_remaining_inr=1000, approval_rate=0.3)
        self.assertGreater(s_high, s_low)

    def test_dual_workflow_orchestrator_retry_recovery_and_kill_switch(self) -> None:
        future = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        create_campaign(
            self.db,
            campaign_id="cmp_flow",
            platform="indclipping",
            owner="Creator",
            title="Flow Test",
            asset_mode="both",
            brief_snapshot="Brief text",
            permission_evidence="Email ok",
            india_eligible=True,
            allowed_platforms=["youtube"],
            ends_at_utc=future,
        )
        orch = JobOrchestrator(self.db)
        orch.register_source(source_id="src_ready", campaign_id="cmp_flow", asset_kind="ready_made_clip")
        orch.register_source(source_id="src_long", campaign_id="cmp_flow", asset_kind="long_form_source")

        # Workflow A: ready-made clip skips long-form stages
        j_ready = orch.enqueue_job(campaign_id="cmp_flow", source_id="src_ready", workflow="ready_made_clips")
        jid_a = j_ready["job_id"]
        orch.transition(jid_a, "permission_check")
        orch.transition(jid_a, "queued")
        orch.transition(jid_a, "inspecting")
        with self.assertRaises(ValueError):
            orch.transition(jid_a, "transcribing")
        orch.transition(jid_a, "quality_check")
        orch.transition(jid_a, "compliance_check")

        # Kill switch blocks publishing transition
        set_kill_switch(self.db, True, reason="unit_test")
        self.assertTrue(is_kill_switch_active(self.db))
        with self.assertRaises(RuntimeError):
            orch.transition(jid_a, "ready_to_publish")
        set_kill_switch(self.db, False, reason="unit_test_done")

        orch.transition(jid_a, "ready_to_publish")

        # Crash recovery moves in-flight jobs back to queued
        j_long = orch.enqueue_job(campaign_id="cmp_flow", source_id="src_long", workflow="long_form_source", max_retries=2)
        jid_b = j_long["job_id"]
        orch.transition(jid_b, "permission_check")
        orch.transition(jid_b, "queued")
        orch.transition(jid_b, "inspecting")
        recovered = orch.recover_stale_jobs()
        self.assertIn(jid_b, recovered)
        self.assertEqual(orch.get_job(jid_b)["state"], "queued")

        # Bounded retries -> dead_letter
        r1 = orch.record_failure(jid_b, "temp error with token=supersecret")
        self.assertEqual(r1["state"], "failed")
        self.assertNotIn("supersecret", r1["last_error"])
        r2 = orch.record_failure(jid_b, "permanent error")
        self.assertEqual(r2["state"], "dead_letter")

        # Cursor replay returns ordered events
        events = orch.replay_events_since(0)
        seqs = [e["event_seq"] for e in events]
        self.assertEqual(seqs, sorted(seqs))
        self.assertGreater(len(events), 5)

    def test_financial_ledger_separation_and_export(self) -> None:
        create_campaign(
            self.db,
            campaign_id="cmp_fin",
            platform="content_rewards",
            owner="BrandX",
            title="Finance Test",
            asset_mode="long_form_source",
            brief_snapshot="Brief",
            permission_evidence="License ok",
            india_eligible=True,
            allowed_platforms=["youtube"],
        )
        record_payout_entry(self.db, campaign_id="cmp_fin", bucket="estimated", amount=10.0, currency="USD", fx_rate_to_inr=85.0)
        record_payout_entry(self.db, campaign_id="cmp_fin", bucket="approved", amount=500.0, currency="INR", fees_inr=25.0)
        record_payout_entry(self.db, campaign_id="cmp_fin", bucket="received", amount=300.0, currency="INR", fees_inr=10.0, payment_reference="UPI123")

        summary = get_financial_summary(self.db, "cmp_fin")
        self.assertEqual(summary["estimated"], 850.0)
        self.assertEqual(summary["approved"], 475.0)
        self.assertEqual(summary["payout_pending"], 0.0)
        self.assertEqual(summary["received"], 290.0)
        self.assertEqual(summary["total_fees_inr"], 35.0)

        paths = export_ledger(self.db, self.tmp_dir / "reports")
        self.assertTrue(Path(paths["json"]).exists())
        self.assertTrue(Path(paths["csv"]).exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_deterministic_qc_with_real_synthetic_mp4(self) -> None:
        future = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        create_campaign(
            self.db,
            campaign_id="cmp_qc",
            platform="strmly",
            owner="QCBrand",
            title="QC Test",
            asset_mode="ready_made_clips",
            brief_snapshot="QC rules",
            permission_evidence="Signed ok",
            india_eligible=True,
            allowed_platforms=["youtube", "instagram"],
            allowed_transformations=["captions"],
            ends_at_utc=future,
        )

        good_mp4 = self.tmp_dir / "good_9x16.mp4"
        _generate_synthetic_video(good_mp4, width=720, height=1280, duration=18, with_audio=True)

        qc_pass = evaluate_clip_qc(
            file_path=good_mp4,
            db=self.db,
            campaign_id="cmp_qc",
            min_duration_sec=15.0,
            max_duration_sec=60.0,
            caption_text="#ad great insight",
            tags=["#shorts", "#ad"],
            required_tags=["#ad"],
            required_disclosure="#ad",
            origin_workflow="ready_made_clips",
            transforms_applied=["captions"],
            allowed_transformations=["captions"],
        )
        self.assertTrue(qc_pass["passed"], f"Expected pass, got failures: {qc_pass['failures']}")

        # Disallowed transformation on ready-made clip fails
        qc_bad_tx = evaluate_clip_qc(
            file_path=good_mp4,
            db=self.db,
            campaign_id="cmp_qc",
            origin_workflow="ready_made_clips",
            transforms_applied=["remove_watermark"],
            allowed_transformations=["captions"],
            check_decode=False,
        )
        self.assertFalse(qc_bad_tx["passed"])
        self.assertTrue(any("Disallowed transformations" in f for f in qc_bad_tx["failures"]))

        # Wrong aspect ratio + missing audio fails
        bad_mp4 = self.tmp_dir / "bad_16x9.mp4"
        _generate_synthetic_video(bad_mp4, width=640, height=360, duration=5, with_audio=False)
        qc_bad = evaluate_clip_qc(file_path=bad_mp4, db=self.db, campaign_id="cmp_qc", min_duration_sec=15.0)
        self.assertFalse(qc_bad["passed"])
        self.assertGreaterEqual(len(qc_bad["failures"]), 3)

        # Duplicate hash detection
        sha = compute_sha256_file(good_mp4)
        self.assertEqual(sha, qc_pass["output_sha256"])

    def test_hardware_health_check(self) -> None:
        h = run_health_check(self.tmp_dir)
        self.assertIn("python_version", h)
        self.assertIn("resource_profile", h)
        self.assertEqual(h["resource_profile"]["max_concurrent_heavy_models"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
