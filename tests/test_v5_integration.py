"""Integration tests for Workflow A pipeline, publishing adapters, and monitoring server."""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clipping_factory.campaigns import create_campaign
from clipping_factory.db import Database, is_kill_switch_active, set_kill_switch, utc_now
from clipping_factory.marketplace import seed_platform_registry
from clipping_factory.pipeline import process_ready_made_clip
from clipping_factory.publishing import InstagramReelsPublisher, YouTubeShortsPublisher
from clipping_factory.server import create_pairing_code, start_in_background


def _make_vertical_mp4(out_path: Path, duration: int = 16) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=darkgreen:s=720x1280:d={duration}:r=30",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=520:duration={duration}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)


class TestClippingFactoryIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.db = Database(self.tmp_dir / "int_cf.db")
        self.db.initialize()
        seed_platform_registry(self.db)

        future = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
        create_campaign(
            self.db,
            campaign_id="cmp_int",
            platform="strmly",
            owner="TestCreator",
            title="Integration Campaign",
            asset_mode="ready_made_clips",
            brief_snapshot="Allowed captions only. #ad required.",
            permission_evidence="Signed PDF ref 1",
            india_eligible=True,
            allowed_platforms=["youtube", "instagram"],
            allowed_transformations=["captions"],
            required_tags=["#ad"],
            required_disclosure="#ad",
            ends_at_utc=future,
        )
        now = utc_now()
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO social_accounts (account_id, platform, handle, account_type, auth_status, paused, daily_post_cap, created_at_utc, updated_at_utc)
                VALUES ('yt_1', 'youtube', '@storyfactory_tales', 'channel', 'authorized', 0, 6, ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO social_accounts (account_id, platform, handle, account_type, auth_status, paused, daily_post_cap, created_at_utc, updated_at_utc)
                VALUES ('ig_personal', 'instagram', '@personal_test', 'personal', 'unverified', 0, 3, ?, ?)
                """,
                (now, now),
            )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_workflow_a_and_publishers(self) -> None:
        clip_file = self.tmp_dir / "ready_clip.mp4"
        _make_vertical_mp4(clip_file, duration=16)

        res = process_ready_made_clip(
            self.db,
            campaign_id="cmp_int",
            file_path=clip_file,
            caption_text="Demo clip #ad",
            tags=["#shorts", "#ad"],
            transforms_applied=["captions"],
            dry_run=True,
        )
        self.assertTrue(res["ok"], f"Workflow A failed: {res}")
        self.assertEqual(res["state"], "ready_to_publish")

        # Duplicate ready-made clip is blocked by SHA-256 QC check
        dup = process_ready_made_clip(
            self.db,
            campaign_id="cmp_int",
            file_path=clip_file,
            caption_text="Demo clip #ad",
            tags=["#shorts", "#ad"],
            check_decode=False,
        )
        self.assertFalse(dup["ok"])
        self.assertTrue(any("Duplicate output hash" in f for f in dup["failures"]))

        # YouTube publisher dry-run & idempotency
        yt = YouTubeShortsPublisher(self.db, "yt_1")
        pub1 = yt.publish_clip(
            clip_id=res["clip_id"],
            campaign_id="cmp_int",
            source_id=res["source_id"],
            clip_hash=res["output_sha256"],
            file_path=str(clip_file),
            title="Test Short",
            description="Test #ad",
            dry_run=True,
        )
        self.assertTrue(pub1["ok"])
        self.assertTrue(pub1["dry_run"])

        # Simulate already-published record -> retry skips duplicate upload
        yt.record_publication(
            publication_key=pub1["publication_key"],
            clip_id=res["clip_id"],
            campaign_id="cmp_int",
            status="published",
            platform_post_id="VID123",
            platform_url="shorts/VID123",
        )
        pub2 = yt.publish_clip(
            clip_id=res["clip_id"],
            campaign_id="cmp_int",
            source_id=res["source_id"],
            clip_hash=res["output_sha256"],
            file_path=str(clip_file),
            title="Test Short",
            description="Test #ad",
            dry_run=False,
        )
        self.assertTrue(pub2["ok"])
        self.assertTrue(pub2["skipped_duplicate"])
        self.assertEqual(pub2["platform_post_id"], "VID123")

        # Instagram publisher blocks personal account honestly
        ig = InstagramReelsPublisher(self.db, "ig_personal")
        ig_res = ig.publish_clip(
            clip_id=res["clip_id"],
            campaign_id="cmp_int",
            source_id=res["source_id"],
            clip_hash=res["output_sha256"],
            file_path=str(clip_file),
            title="Test Reel",
            description="Test #ad",
            dry_run=True,
        )
        self.assertFalse(ig_res["ok"])
        self.assertTrue(ig_res["blocked"])
        self.assertIn("Personal Instagram", ig_res["reason"])

    def test_monitoring_server_pairing_replay_controls_and_revoke(self) -> None:
        server, thread = start_in_background(self.db, host="127.0.0.1", port=0)
        port = server.server_address[1]
        try:
            # /health works without auth
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/health")
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            r.read()
            conn.close()

            # /status blocked without bearer token
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/status")
            r = conn.getresponse()
            self.assertEqual(r.status, 401)
            r.read()
            conn.close()

            # Pair using single-use code
            code = create_pairing_code(self.db)["pairing_code"]
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            body = json.dumps({"pairing_code": code, "device_name": "pixel_test"})
            conn.request("POST", "/pair", body=body, headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            pair_data = json.loads(r.read().decode("utf-8"))
            conn.close()

            token = pair_data["access_token"]
            dev_id = pair_data["device_id"]
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

            # Reusing same pairing code fails
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", "/pair", body=body, headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            self.assertEqual(r.status, 403)
            r.read()
            conn.close()

            # Authorized /status and /events
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/status", headers=headers)
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            r.read()
            conn.close()

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/events?after_seq=0", headers=headers)
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            r.read()
            conn.close()

            # Kill switch control via API
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", "/controls/kill", body=json.dumps({"reason": "api_test"}), headers=headers)
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            r.read()
            conn.close()
            self.assertTrue(is_kill_switch_active(self.db))
            set_kill_switch(self.db, False, reason="cleanup")

            # Revoke device -> subsequent call is 401
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", "/devices/revoke", body=json.dumps({"device_id": dev_id}), headers=headers)
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            r.read()
            conn.close()

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/status", headers=headers)
            r = conn.getresponse()
            self.assertEqual(r.status, 401)
            r.read()
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
