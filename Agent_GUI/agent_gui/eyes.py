"""Eyes module: fast screenshots, active window info, Windows UIA elements, and optional OCR."""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import resolve_path


class Eyes:
    """Gives an AI agent visual awareness of the Windows 11 desktop."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        e_cfg = cfg.get("eyes", {})
        self.capture_dir: Path = resolve_path(e_cfg.get("capture_dir", "work/captures"))
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.default_monitor: int = int(e_cfg.get("default_monitor", 1))
        self.max_ui_elements: int = int(e_cfg.get("max_ui_elements", 80))
        self.ocr_enabled: bool = bool(e_cfg.get("ocr_enabled", True))

    def get_screen_size(self) -> dict[str, int]:
        import mss

        with mss.mss() as sct:
            idx = self.default_monitor if self.default_monitor < len(sct.monitors) else 0
            mon = sct.monitors[idx]
            return {
                "width": int(mon["width"]),
                "height": int(mon["height"]),
                "left": int(mon["left"]),
                "top": int(mon["top"]),
            }

    def capture_screen(
        self,
        monitor: int | None = None,
        save: bool = True,
        return_base64: bool = False,
        max_width: int = 1280,
    ) -> dict[str, Any]:
        """Capture a fast desktop screenshot using mss."""
        import mss
        from PIL import Image

        mon_idx = self.default_monitor if monitor is None else monitor
        with mss.mss() as sct:
            if mon_idx >= len(sct.monitors):
                mon_idx = 0
            raw = sct.grab(sct.monitors[mon_idx])
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

        orig_w, orig_h = img.size
        saved_path: str | None = None
        if save:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            out_path = self.capture_dir / f"screen_{stamp}.png"
            img.save(out_path, format="PNG")
            saved_path = str(out_path)

        payload: dict[str, Any] = {
            "width": orig_w,
            "height": orig_h,
            "monitor": mon_idx,
            "path": saved_path,
        }
        if return_base64:
            preview = img
            if max_width > 0 and orig_w > max_width:
                ratio = max_width / float(orig_w)
                preview = img.resize((max_width, int(orig_h * ratio)))
            buf = io.BytesIO()
            preview.save(buf, format="PNG")
            payload["image_base64"] = base64.b64encode(buf.getvalue()).decode("ascii")
            payload["preview_width"] = preview.width
            payload["preview_height"] = preview.height
        return payload

    def get_active_window(self) -> dict[str, Any]:
        """Return title and bounds of the currently focused window."""
        try:
            import pygetwindow as gw

            win = gw.getActiveWindow()
            if win is None:
                return {"found": False, "title": None}
            return {
                "found": True,
                "title": win.title,
                "left": int(win.left),
                "top": int(win.top),
                "width": int(win.width),
                "height": int(win.height),
            }
        except Exception as exc:
            return {"found": False, "error": str(exc)}

    def list_windows(self, limit: int = 30) -> list[dict[str, Any]]:
        """List visible top-level windows."""
        try:
            import pygetwindow as gw

            out: list[dict[str, Any]] = []
            for win in gw.getAllWindows():
                title = (win.title or "").strip()
                if not title:
                    continue
                out.append(
                    {
                        "title": title,
                        "left": int(win.left),
                        "top": int(win.top),
                        "width": int(win.width),
                        "height": int(win.height),
                    }
                )
                if len(out) >= limit:
                    break
            return out
        except Exception as exc:
            return [{"error": str(exc)}]

    def list_ui_elements(self, limit: int | None = None) -> dict[str, Any]:
        """Inspect interactive UI Automation elements in the active Windows 11 window."""
        cap = self.max_ui_elements if limit is None else max(1, min(limit, 300))
        try:
            from pywinauto import Desktop

            desktop = Desktop(backend="uia")
            win = desktop.window(active_only=True)
            title = win.window_text()
            elements: list[dict[str, Any]] = []
            for ctrl in win.descendants():
                try:
                    info = ctrl.element_info
                    name = (info.name or "").strip()
                    ctype = str(info.control_type or "")
                    rect = info.rectangle
                    if not rect or rect.width() <= 0 or rect.height() <= 0:
                        continue
                    if not name and ctype not in ("Button", "Edit", "ComboBox", "CheckBox", "MenuItem", "TabItem", "Hyperlink"):
                        continue
                    elements.append(
                        {
                            "name": name[:120],
                            "type": ctype,
                            "center_x": int((rect.left + rect.right) / 2),
                            "center_y": int((rect.top + rect.bottom) / 2),
                            "rect": {
                                "left": int(rect.left),
                                "top": int(rect.top),
                                "right": int(rect.right),
                                "bottom": int(rect.bottom),
                            },
                        }
                    )
                    if len(elements) >= cap:
                        break
                except Exception:
                    continue
            return {"window_title": title, "count": len(elements), "elements": elements}
        except Exception as exc:
            return {"window_title": None, "count": 0, "elements": [], "error": str(exc)}

    def _windows_ocr(self, image_path: str) -> dict[str, Any]:
        """Run built-in offline Windows 11 OCR via PowerShell WinRT and return word/line boxes."""
        import json
        import os
        import subprocess

        ps_script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$null = [System.IO.WindowsRuntimeStreamExtensions]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$path = $env:AGENT_GUI_OCR_PATH
$fs = [System.IO.File]::OpenRead($path)
try {
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
    try {
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if (-not $engine) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new("en-US"))
        }
        $ocrResult = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lineItems = New-Object System.Collections.Generic.List[object]
        $wordItems = New-Object System.Collections.Generic.List[object]
        $plainLines = New-Object System.Collections.Generic.List[string]
        foreach ($line in $ocrResult.Lines) {
            $plainLines.Add($line.Text)
            $minX = [double]::PositiveInfinity
            $minY = [double]::PositiveInfinity
            $maxX = 0.0
            $maxY = 0.0
            foreach ($w in $line.Words) {
                $r = $w.BoundingRect
                $lx = [int][Math]::Round($r.X)
                $ly = [int][Math]::Round($r.Y)
                $lw = [int][Math]::Round($r.Width)
                $lh = [int][Math]::Round($r.Height)
                $wordItems.Add(@{
                    text = $w.Text
                    left = $lx
                    top = $ly
                    width = $lw
                    height = $lh
                    center_x = [int][Math]::Round($r.X + ($r.Width / 2.0))
                    center_y = [int][Math]::Round($r.Y + ($r.Height / 2.0))
                })
                if ($r.X -lt $minX) { $minX = $r.X }
                if ($r.Y -lt $minY) { $minY = $r.Y }
                if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
                if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
            }
            if ($minX -ne [double]::PositiveInfinity) {
                $ll = [int][Math]::Round($minX)
                $lt = [int][Math]::Round($minY)
                $lw = [int][Math]::Round($maxX - $minX)
                $lh = [int][Math]::Round($maxY - $minY)
                $lineItems.Add(@{
                    text = $line.Text
                    left = $ll
                    top = $lt
                    width = $lw
                    height = $lh
                    center_x = [int][Math]::Round(($minX + $maxX) / 2.0)
                    center_y = [int][Math]::Round(($minY + $maxY) / 2.0)
                })
            }
        }
        $payload = @{
            text = ($plainLines -join "`n")
            lines = $lineItems
            words = $wordItems
        }
        [Console]::Write(($payload | ConvertTo-Json -Compress -Depth 4))
    } finally {
        if ($ras) { $ras.Dispose() }
    }
} finally {
    $fs.Dispose()
}
"""
        env = os.environ.copy()
        env["AGENT_GUI_OCR_PATH"] = str(Path(image_path).resolve())
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or f"exit {proc.returncode}").strip())
        data = json.loads(proc.stdout)
        return {
            "ok": True,
            "engine": "windows_ocr",
            "text": str(data.get("text", "")).strip(),
            "lines": list(data.get("lines", []) or []),
            "words": list(data.get("words", []) or []),
            "image_path": str(Path(image_path).resolve()),
        }

    def read_text_ocr(self, image_path: str | None = None) -> dict[str, Any]:
        """Run offline OCR using built-in Windows 11 OCR (with bounding boxes), or pytesseract fallback."""
        if not self.ocr_enabled:
            return {"ok": False, "text": "", "lines": [], "words": [], "note": "OCR disabled in config.json."}
        target_path = image_path
        if not target_path:
            cap = self.capture_screen(save=True, return_base64=False)
            target_path = cap["path"]
        if not target_path or not Path(target_path).exists():
            return {"ok": False, "text": "", "lines": [], "words": [], "error": f"Image not found: {target_path}"}

        try:
            return self._windows_ocr(target_path)
        except Exception as win_exc:
            try:
                import pytesseract
                from PIL import Image

                img = Image.open(target_path)
                text = pytesseract.image_to_string(img)
                return {
                    "ok": True,
                    "engine": "tesseract",
                    "text": text.strip(),
                    "lines": [],
                    "words": [],
                    "image_path": str(Path(target_path).resolve()),
                }
            except Exception as tess_exc:
                return {
                    "ok": False,
                    "text": "",
                    "lines": [],
                    "words": [],
                    "error": f"windows_ocr failed: {win_exc}; tesseract fallback failed: {tess_exc}",
                }

    def find_text(self, query: str, image_path: str | None = None, exact: bool = False) -> dict[str, Any]:
        """Find text on screen using OCR bounding boxes and return desktop coordinates."""
        needle = (query or "").strip().lower()
        if not needle:
            return {"ok": False, "query": query, "count": 0, "matches": [], "error": "Query cannot be empty."}

        offset_x = 0
        offset_y = 0
        if not image_path:
            try:
                bounds = self.get_screen_size()
                offset_x = int(bounds.get("left", 0))
                offset_y = int(bounds.get("top", 0))
            except Exception:
                offset_x = 0
                offset_y = 0

        ocr = self.read_text_ocr(image_path=image_path)
        if not ocr.get("ok"):
            return {
                "ok": False,
                "query": query,
                "count": 0,
                "matches": [],
                "error": ocr.get("error", "OCR failed."),
            }

        is_phrase = " " in needle
        matches: list[dict[str, Any]] = []

        def _check_item(item: dict[str, Any], kind: str) -> None:
            raw_text = str(item.get("text", "")).strip()
            low = raw_text.lower()
            if exact:
                hit = low == needle
            else:
                hit = needle in low
            if not hit:
                return
            left = int(item.get("left", 0)) + offset_x
            top = int(item.get("top", 0)) + offset_y
            width = int(item.get("width", 0))
            height = int(item.get("height", 0))
            matches.append(
                {
                    "text": raw_text,
                    "kind": kind,
                    "exact": low == needle,
                    "left": left,
                    "top": top,
                    "width": width,
                    "height": height,
                    "center_x": int(item.get("center_x", 0)) + offset_x,
                    "center_y": int(item.get("center_y", 0)) + offset_y,
                }
            )

        if not is_phrase:
            for w in ocr.get("words", []):
                _check_item(w, "word")
        for line in ocr.get("lines", []):
            _check_item(line, "line")

        # Prefer exact matches first, then words (tighter click target) over full lines, then shorter text.
        matches.sort(key=lambda m: (0 if m["exact"] else 1, 0 if m["kind"] == "word" else 1, len(m["text"])))
        return {
            "ok": True,
            "query": query,
            "engine": ocr.get("engine"),
            "count": len(matches),
            "matches": matches,
            "image_path": ocr.get("image_path"),
        }

    def wait_for_text(
        self,
        query: str,
        timeout_sec: float = 10.0,
        poll_sec: float = 0.5,
        exact: bool = False,
    ) -> dict[str, Any]:
        """Poll OCR until query appears on screen or timeout_sec elapses."""
        import time

        needle = (query or "").strip()
        if not needle:
            return {"ok": False, "found": False, "error": "Query cannot be empty."}
        timeout = max(0.5, min(float(timeout_sec), 120.0))
        poll = max(0.1, min(float(poll_sec), 5.0))
        start = time.time()
        attempts = 0
        last_err = None
        while True:
            attempts += 1
            res = self.find_text(needle, exact=exact)
            if res.get("ok") and res.get("count", 0) > 0:
                return {
                    "ok": True,
                    "found": True,
                    "query": needle,
                    "attempts": attempts,
                    "elapsed_sec": round(time.time() - start, 2),
                    "match": res["matches"][0],
                    "count": res["count"],
                }
            if not res.get("ok"):
                last_err = res.get("error")
            if (time.time() - start) >= timeout:
                return {
                    "ok": False,
                    "found": False,
                    "query": needle,
                    "attempts": attempts,
                    "elapsed_sec": round(time.time() - start, 2),
                    "error": last_err or f"Timed out after {timeout}s waiting for '{needle}'",
                }
            time.sleep(poll)

    def wait_for_window(
        self,
        title_substring: str,
        timeout_sec: float = 10.0,
        poll_sec: float = 0.5,
    ) -> dict[str, Any]:
        """Poll open windows until a title containing title_substring appears or timeout."""
        import time

        needle = (title_substring or "").strip().lower()
        if not needle:
            return {"ok": False, "found": False, "error": "title_substring cannot be empty."}
        timeout = max(0.5, min(float(timeout_sec), 120.0))
        poll = max(0.1, min(float(poll_sec), 5.0))
        start = time.time()
        attempts = 0
        while True:
            attempts += 1
            wins = self.list_windows()
            for w in wins:
                title = str(w.get("title", ""))
                if needle in title.lower():
                    return {
                        "ok": True,
                        "found": True,
                        "attempts": attempts,
                        "elapsed_sec": round(time.time() - start, 2),
                        "window": w,
                    }
            if (time.time() - start) >= timeout:
                return {
                    "ok": False,
                    "found": False,
                    "attempts": attempts,
                    "elapsed_sec": round(time.time() - start, 2),
                    "error": f"Timed out after {timeout}s waiting for window '{title_substring}'",
                }
            time.sleep(poll)

    def find_image(
        self,
        template_path: str,
        image_path: str | None = None,
        threshold: float = 0.85,
        max_matches: int = 5,
    ) -> dict[str, Any]:
        """Find a PNG/image template on screen (uses OpenCV if installed, otherwise Pillow)."""
        tpl_file = Path(template_path).expanduser().resolve()
        if not tpl_file.is_file():
            return {"ok": False, "count": 0, "matches": [], "error": f"Template not found: {template_path}"}

        offset_x = 0
        offset_y = 0
        target_path = image_path
        if not target_path:
            cap = self.capture_screen(save=True, return_base64=False)
            target_path = cap["path"]
            try:
                bounds = self.get_screen_size()
                offset_x = int(bounds.get("left", 0))
                offset_y = int(bounds.get("top", 0))
            except Exception:
                offset_x = 0
                offset_y = 0
        src_file = Path(target_path).expanduser().resolve()
        if not src_file.is_file():
            return {"ok": False, "count": 0, "matches": [], "error": f"Screenshot not found: {target_path}"}

        thr = max(0.1, min(float(threshold), 0.999))
        cap_matches = max(1, min(int(max_matches), 20))

        # Prefer OpenCV if available
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore

            src = cv2.imread(str(src_file), cv2.IMREAD_COLOR)
            tpl = cv2.imread(str(tpl_file), cv2.IMREAD_COLOR)
            if src is None or tpl is None:
                return {"ok": False, "count": 0, "matches": [], "error": "Failed to decode source or template image."}
            th, tw = tpl.shape[:2]
            if th > src.shape[0] or tw > src.shape[1]:
                return {"ok": False, "count": 0, "matches": [], "error": "Template is larger than source image."}
            res = cv2.matchTemplate(src, tpl, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.where(res >= thr)
            scored = sorted(((float(res[y, x]), int(x), int(y)) for y, x in zip(ys, xs)), reverse=True)
            matches: list[dict[str, Any]] = []
            for score, x, y in scored:
                if any(abs(x - m["left"] + offset_x) < tw // 2 and abs(y - m["top"] + offset_y) < th // 2 for m in matches):
                    continue
                matches.append({
                    "score": round(score, 4),
                    "left": x + offset_x,
                    "top": y + offset_y,
                    "width": int(tw),
                    "height": int(th),
                    "center_x": x + int(tw // 2) + offset_x,
                    "center_y": y + int(th // 2) + offset_y,
                })
                if len(matches) >= cap_matches:
                    break
            return {"ok": True, "engine": "opencv", "count": len(matches), "matches": matches, "image_path": str(src_file)}
        except ImportError:
            pass

        # Zero-dep Pillow fallback (sampled grayscale SAD matching)
        try:
            from PIL import Image

            src_img = Image.open(src_file).convert("L")
            tpl_img = Image.open(tpl_file).convert("L")
            sw, sh = src_img.size
            tw, th = tpl_img.size
            if tw > sw or th > sh:
                return {"ok": False, "count": 0, "matches": [], "error": "Template is larger than source image."}

            src_px = src_img.load()
            tpl_px = tpl_img.load()
            step = 2 if (sw * sh > 600_000) else 1
            sample_step_t = max(1, min(tw, th) // 16)
            samples = [
                (tx, ty, tpl_px[tx, ty])
                for ty in range(0, th, sample_step_t)
                for tx in range(0, tw, sample_step_t)
            ]
            max_diff = 255.0 * len(samples)
            candidates: list[tuple[float, int, int]] = []
            for y in range(0, sh - th + 1, step):
                for x in range(0, sw - tw + 1, step):
                    diff = 0
                    for tx, ty, tv in samples:
                        diff += abs(src_px[x + tx, y + ty] - tv)
                    score = 1.0 - (diff / max_diff)
                    if score >= thr:
                        candidates.append((score, x, y))
            candidates.sort(reverse=True)
            matches = []
            for score, x, y in candidates:
                if any(abs(x + offset_x - m["left"]) < tw // 2 and abs(y + offset_y - m["top"]) < th // 2 for m in matches):
                    continue
                matches.append({
                    "score": round(score, 4),
                    "left": x + offset_x,
                    "top": y + offset_y,
                    "width": tw,
                    "height": th,
                    "center_x": x + (tw // 2) + offset_x,
                    "center_y": y + (th // 2) + offset_y,
                })
                if len(matches) >= cap_matches:
                    break
            return {"ok": True, "engine": "pillow", "count": len(matches), "matches": matches, "image_path": str(src_file)}
        except Exception as exc:
            return {"ok": False, "count": 0, "matches": [], "error": str(exc)}
