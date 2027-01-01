"""Automated test suite for Agent_GUI (SafetyGuard, Hands, TerminalTool, Eyes, FileQueueBridge)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_gui.bridge import FileQueueBridge
from agent_gui.eyes import Eyes
from agent_gui.hands import Hands
from agent_gui.safety import SafetyGuard
from agent_gui.terminal import TerminalTool


def _make_cfg(tmp_dir: Path, dry_run: bool = True) -> dict:
    return {
        "safety": {
            "dry_run": dry_run,
            "pyautogui_failsafe": True,
            "kill_switch_hotkey": "f12",
            "action_pause_sec": 0.0,
            "log_file": str(tmp_dir / "logs" / "actions.jsonl"),
        },
        "eyes": {
            "capture_dir": str(tmp_dir / "captures"),
            "default_monitor": 1,
            "max_ui_elements": 80,
            "ocr_enabled": True,
        },
        "bridge": {
            "queue_dir": str(tmp_dir / "queue"),
            "poll_interval_sec": 0.05,
        },
    }


class TestSafetyGuard(unittest.TestCase):
    def test_dry_run_and_kill_switch_and_logging(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            safety = SafetyGuard(_make_cfg(Path(td), dry_run=True))

            allowed, status = safety.check_allowed("click", {"x": 10, "y": 20})
            self.assertFalse(allowed)
            self.assertEqual(status, "dry_run")

            safety.set_dry_run(False)
            allowed, status = safety.check_allowed("click", {"x": 10, "y": 20})
            self.assertTrue(allowed)
            self.assertEqual(status, "execute")

            safety.trigger_kill(reason="unit_test")
            allowed, status = safety.check_allowed("click", {"x": 10, "y": 20})
            self.assertFalse(allowed)
            self.assertEqual(status, "blocked_killed")

            safety.reset_kill()
            allowed, status = safety.check_allowed("click", {"x": 10, "y": 20})
            self.assertTrue(allowed)

            logs = safety.read_logs(limit=20)
            self.assertGreaterEqual(len(logs), 5)


class TestHands(unittest.TestCase):
    def test_dry_run_blocks_execution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hands = Hands(SafetyGuard(_make_cfg(Path(td), dry_run=True)))
            res = hands.move_mouse(500, 400, duration=0.1)
            self.assertFalse(res["executed"])
            self.assertEqual(res["status"], "dry_run")

            res_click = hands.click(x=500, y=400, button="left", clicks=1)
            self.assertFalse(res_click["executed"])
            self.assertEqual(res_click["status"], "dry_run")


class TestTerminalTool(unittest.TestCase):
    def test_dry_run_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            term = TerminalTool(SafetyGuard(_make_cfg(Path(td), dry_run=True)))
            self.assertEqual(term.run_command("Write-Output HI")["status"], "dry_run")
            self.assertEqual(term.run_command("", shell="powershell")["status"], "error")
            self.assertEqual(term.run_command("echo hi", shell="invalid_sh")["status"], "error")
            self.assertEqual(term.run_command("echo hi", cwd=str(Path(td) / "missing"))["status"], "error")

    def test_live_powershell_and_cmd_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            term = TerminalTool(SafetyGuard(_make_cfg(Path(td), dry_run=False)))
            r_ps = term.run_command("Write-Output TEST_PS_OK", shell="powershell", timeout=15)
            self.assertTrue(r_ps["executed"])
            self.assertEqual(r_ps["status"], "ok")
            self.assertIn("TEST_PS_OK", r_ps["stdout"])

            r_cmd = term.run_command("echo TEST_CMD_OK", shell="cmd", timeout=15)
            self.assertTrue(r_cmd["executed"])
            self.assertEqual(r_cmd["status"], "ok")
            self.assertIn("TEST_CMD_OK", r_cmd["stdout"])

            r_to = term.run_command("Start-Sleep -Seconds 5", shell="powershell", timeout=1)
            self.assertTrue(r_to["timed_out"])
            self.assertEqual(r_to["status"], "timeout")


class TestEyesFindText(unittest.TestCase):
    def test_find_text_prefers_exact_word_over_line(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            eyes = Eyes(_make_cfg(Path(td), dry_run=True))
            fake_ocr = {
                "ok": True,
                "engine": "windows_ocr",
                "text": "Click Save Now\nSave",
                "lines": [
                    {"text": "Click Save Now", "left": 100, "top": 50, "width": 140, "height": 20, "center_x": 170, "center_y": 60},
                    {"text": "Save", "left": 300, "top": 200, "width": 50, "height": 20, "center_x": 325, "center_y": 210},
                ],
                "words": [
                    {"text": "Click", "left": 100, "top": 50, "width": 40, "height": 20, "center_x": 120, "center_y": 60},
                    {"text": "Save", "left": 145, "top": 50, "width": 40, "height": 20, "center_x": 165, "center_y": 60},
                    {"text": "Now", "left": 190, "top": 50, "width": 40, "height": 20, "center_x": 210, "center_y": 60},
                    {"text": "Save", "left": 300, "top": 200, "width": 50, "height": 20, "center_x": 325, "center_y": 210},
                ],
                "image_path": "fake.png",
            }
            with patch.object(eyes, "read_text_ocr", return_value=fake_ocr):
                res = eyes.find_text("save", image_path="fake.png")
                self.assertTrue(res["ok"])
                self.assertGreaterEqual(res["count"], 2)
                self.assertEqual(res["matches"][0]["kind"], "word")
                self.assertTrue(res["matches"][0]["exact"])

                phrase = eyes.find_text("Click Save", image_path="fake.png")
                self.assertEqual(phrase["count"], 1)
                self.assertEqual(phrase["matches"][0]["kind"], "line")


class TestFileQueueBridge(unittest.TestCase):
    def test_inbox_to_outbox_health_and_unknown_action(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = _make_cfg(Path(td), dry_run=True)
            safety = SafetyGuard(cfg)
            eyes = Eyes(cfg)
            hands = Hands(safety)
            terminal = TerminalTool(safety)
            bridge = FileQueueBridge(cfg, safety, eyes, hands, terminal)

            req_ok = bridge.inbox_dir / "t1.json"
            req_ok.write_text(json.dumps({"id": "t1", "action": "health", "params": {}}), encoding="utf-8")
            out_ok = bridge.process_one(req_ok)
            data_ok = json.loads(out_ok.read_text(encoding="utf-8"))
            self.assertTrue(data_ok["ok"])
            self.assertEqual(data_ok["id"], "t1")
            self.assertFalse(req_ok.exists())

            req_bad = bridge.inbox_dir / "t2.json"
            req_bad.write_text(json.dumps({"id": "t2", "action": "does.not.exist"}), encoding="utf-8")
            out_bad = bridge.process_one(req_bad)
            data_bad = json.loads(out_bad.read_text(encoding="utf-8"))
            self.assertFalse(data_bad["ok"])
            self.assertIn("Unknown action", data_bad["error"])


class TestMediaTool(unittest.TestCase):
    def test_get_info_and_audio_stats_mocked(self) -> None:
        from types import SimpleNamespace
        from agent_gui.media import MediaTool

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_video = td_path / "sample.mp4"
            fake_video.write_bytes(b"00")
            media = MediaTool(_make_cfg(td_path))

            probe_json = json.dumps({
                "format": {"format_name": "mov,mp4", "duration": "12.5", "size": "2048"},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080, "avg_frame_rate": "30/1"},
                    {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000", "channels": 2},
                ],
            })
            with patch("agent_gui.media.shutil.which", return_value="ffprobe"), patch(
                "agent_gui.media.subprocess.run",
                return_value=SimpleNamespace(returncode=0, stdout=probe_json, stderr=""),
            ):
                info = media.get_info(str(fake_video))
                self.assertTrue(info["ok"])
                self.assertEqual(info["duration_sec"], 12.5)
                self.assertEqual(info["video"]["width"], 1920)
                self.assertEqual(info["video"]["fps"], 30.0)
                self.assertEqual(info["audio"]["channels"], 2)

            vol_out = "n_samples: 48000\nmean_volume: -18.4 dB\nmax_volume: -1.2 dB\n"
            with patch("agent_gui.media.shutil.which", return_value="ffmpeg"), patch(
                "agent_gui.media.subprocess.run",
                return_value=SimpleNamespace(returncode=0, stdout="", stderr=vol_out),
            ):
                stats = media.audio_stats(str(fake_video))
                self.assertTrue(stats["ok"])
                self.assertEqual(stats["mean_volume_db"], -18.4)
                self.assertEqual(stats["max_volume_db"], -1.2)
                self.assertEqual(stats["n_samples"], 48000)

            missing = media.get_info(str(td_path / "nope.mp4"))
            self.assertFalse(missing["ok"])


class TestBrowserBridge(unittest.TestCase):
    def test_dry_run_and_validation(self) -> None:
        from agent_gui.browser import BrowserBridge

        with tempfile.TemporaryDirectory() as td:
            cfg = _make_cfg(Path(td), dry_run=True)
            b = BrowserBridge(cfg, SafetyGuard(cfg))
            self.assertEqual(b.open_url("ftp://bad.local")["status"], "error")
            self.assertEqual(b.open_url("https://example.com")["status"], "dry_run")
            self.assertEqual(b.close_tab("")["status"], "error")
            self.assertEqual(b.close_tab("TAB_1")["status"], "dry_run")
            self.assertEqual(b.eval_js("")["status"], "error")
            self.assertEqual(b.eval_js("document.title")["status"], "dry_run")
            self.assertEqual(b.click_selector("")["status"], "error")
            self.assertEqual(b.click_selector("#submit")["status"], "dry_run")

    def test_dom_cdp_mocked(self) -> None:
        from agent_gui.browser import BrowserBridge

        with tempfile.TemporaryDirectory() as td:
            cfg = _make_cfg(Path(td), dry_run=False)
            b = BrowserBridge(cfg, SafetyGuard(cfg))
            fake_tab = {"id": "T1", "title": "Demo", "url": "https://example.com", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/T1"}

            with patch.object(b, "_resolve_tab", return_value=fake_tab), patch(
                "agent_gui.browser._cdp_call",
                return_value={"id": 1, "result": {"result": {"type": "string", "value": "Demo"}}},
            ):
                ev = b.eval_js("document.title")
                self.assertTrue(ev["executed"])
                self.assertEqual(ev["status"], "ok")
                self.assertEqual(ev["value"], "Demo")

            with patch.object(b, "_resolve_tab", return_value=fake_tab), patch(
                "agent_gui.browser._cdp_call",
                return_value={"id": 1, "result": {"result": {"type": "object", "value": {"found": True, "title": "Demo", "url": "https://example.com", "length": 11, "truncated": False, "text": "Hello World"}}}},
            ):
                rt = b.read_text()
                self.assertTrue(rt["ok"])
                self.assertEqual(rt["text"], "Hello World")

            with patch.object(b, "_resolve_tab", return_value=fake_tab), patch(
                "agent_gui.browser._cdp_call",
                return_value={"id": 1, "result": {"result": {"type": "object", "value": {"clicked": True, "tag": "BUTTON", "text": "Save"}}}},
            ):
                ck = b.click_selector("button.save")
                self.assertTrue(ck["executed"])
                self.assertEqual(ck["status"], "ok")
                self.assertTrue(ck["clicked"])


class TestNewOfflineTools(unittest.TestCase):
    def test_wait_helpers_and_find_image_and_system_tools(self) -> None:
        from PIL import Image, ImageDraw
        from agent_gui.system_tools import SystemTools

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = _make_cfg(td_path, dry_run=True)
            eyes = Eyes(cfg)
            sys_tools = SystemTools(SafetyGuard(cfg))

            # wait_for_text / wait_for_window mocked
            with patch.object(eyes, "find_text", return_value={"ok": True, "count": 1, "matches": [{"text": "Ready", "center_x": 10, "center_y": 20}]}):
                wt = eyes.wait_for_text("Ready", timeout_sec=1.0, poll_sec=0.1)
                self.assertTrue(wt["found"])
                self.assertEqual(wt["match"]["text"], "Ready")

            with patch.object(eyes, "list_windows", return_value=[{"title": "Brave Browser"}]):
                ww = eyes.wait_for_window("brave", timeout_sec=1.0, poll_sec=0.1)
                self.assertTrue(ww["found"])
                self.assertIn("Brave", ww["window"]["title"])

            # find_image (Pillow fallback)
            src_img = Image.new("RGB", (80, 60), (20, 20, 20))
            draw = ImageDraw.Draw(src_img)
            draw.rectangle([30, 20, 49, 39], fill=(240, 240, 240))
            src_path = td_path / "src.png"
            tpl_path = td_path / "tpl.png"
            src_img.save(src_path)
            src_img.crop((30, 20, 50, 40)).save(tpl_path)
            fi = eyes.find_image(str(tpl_path), image_path=str(src_path), threshold=0.95)
            self.assertTrue(fi["ok"])
            self.assertGreaterEqual(fi["count"], 1)

            # notify / volume dry_run & validation
            self.assertEqual(sys_tools.notify("Hi", "")["status"], "error")
            self.assertEqual(sys_tools.notify("Hi", "Test")["status"], "dry_run")
            self.assertEqual(sys_tools.volume("loud")["status"], "error")
            self.assertEqual(sys_tools.volume("mute")["status"], "dry_run")

            # file_search
            (td_path / "alpha.py").write_text("x=1", encoding="utf-8")
            (td_path / "beta.txt").write_text("hi", encoding="utf-8")
            fs = sys_tools.file_search(str(td_path), extension="py")
            self.assertTrue(fs["ok"])
            self.assertEqual(fs["count"], 1)
            self.assertEqual(fs["files"][0]["name"], "alpha.py")

    def test_file_rw_env_check_window_action_and_summarize_logs(self) -> None:
        from agent_gui.local_brain import LocalBrain
        from agent_gui.system_tools import SystemTools

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg_dry = _make_cfg(td_path, dry_run=True)
            sys_dry = SystemTools(SafetyGuard(cfg_dry))
            hands_dry = Hands(SafetyGuard(cfg_dry))

            self.assertEqual(sys_dry.file_write(str(td_path / "a.txt"), "hello")["status"], "dry_run")
            self.assertEqual(hands_dry.window_action("Brave", "minimize")["status"], "dry_run")
            self.assertEqual(hands_dry.window_action("Brave", "invalid")["status"], "invalid_args")

            cfg_live = _make_cfg(td_path, dry_run=False)
            sys_live = SystemTools(SafetyGuard(cfg_live))
            target = td_path / "sub" / "note.txt"
            w = sys_live.file_write(str(target), "line1\nline2\nline3\n")
            self.assertTrue(w["executed"])
            r = sys_live.file_read(str(target), start_line=2, end_line=3)
            self.assertTrue(r["ok"])
            self.assertEqual(r["content"], "line2\nline3\n")

            env = sys_live.env_check()
            self.assertTrue(env["ok"])
            self.assertIn("git", env["tools"])

            brain = LocalBrain(cfg_live)
            empty_sum = brain.summarize_logs([])
            self.assertTrue(empty_sum["ok"])
            self.assertEqual(empty_sum["count"], 0)


class TestMacroStore(unittest.TestCase):
    def test_save_list_get_replay_delete(self) -> None:
        from agent_gui.macro import MacroStore

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg_dry = _make_cfg(td_path, dry_run=True)
            cfg_dry["macros"] = {"dir": str(td_path / "macros")}
            ms_dry = MacroStore(cfg_dry, SafetyGuard(cfg_dry))
            self.assertEqual(ms_dry.save("demo", [{"action": "health"}])["status"], "dry_run")

            cfg_live = _make_cfg(td_path, dry_run=False)
            cfg_live["macros"] = {"dir": str(td_path / "macros")}
            ms = MacroStore(cfg_live, SafetyGuard(cfg_live))
            self.assertEqual(ms.save("bad name!", [{"action": "health"}])["status"], "error")
            self.assertEqual(ms.save("rec", [{"action": "macro.replay"}])["status"], "error")

            sv = ms.save("demo", [{"action": "health", "params": {}}, {"action": "safety.status", "params": {}}], description="smoke")
            self.assertTrue(sv["executed"])
            self.assertEqual(ms.list_macros()["count"], 1)
            self.assertTrue(ms.get("demo")["ok"])

            seen = []
            def fake_dispatch(action, params):
                seen.append(action)
                return {"ok": True, "action": action}

            rp = ms.replay("demo", fake_dispatch)
            self.assertTrue(rp["ok"])
            self.assertEqual(seen, ["health", "safety.status"])
            self.assertTrue(ms.delete("demo")["executed"])
            self.assertEqual(ms.list_macros()["count"], 0)


if __name__ == "__main__":
    unittest.main()
