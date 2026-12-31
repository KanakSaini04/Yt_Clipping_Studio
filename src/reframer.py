"""Smart 9:16 vertical reframing using OpenCV face detection with damped tracking & safe fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2


def _load_face_cascade():
    if not hasattr(cv2, "CascadeClassifier"):
        return None
    try:
        cascade_path = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
        clf = cv2.CascadeClassifier(cascade_path)
        return clf if not clf.empty() else None
    except Exception:
        return None


def analyze_crop_plan(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Sample frames in [start_sec, end_sec] to decide smart face crop vs blur-bg fallback."""
    r_cfg = cfg.get("reframe", {})
    mode = r_cfg.get("mode", "smart_face")
    fallback_mode = r_cfg.get("fallback_mode", "center_crop")
    out_w = int(cfg.get("output_resolution", {}).get("width", 1080))
    out_h = int(cfg.get("output_resolution", {}).get("height", 1920))
    target_ar = out_w / out_h

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"strategy": "blur_bg", "crop_x": 0, "crop_w": 0, "crop_h": 0, "src_w": 0, "src_h": 0}

    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)

    if src_w == 0 or src_h == 0:
        cap.release()
        return {"strategy": "blur_bg", "crop_x": 0, "crop_w": 0, "crop_h": 0, "src_w": 0, "src_h": 0}

    # Already vertical or narrower than target AR
    if (src_w / src_h) <= target_ar * 1.05:
        cap.release()
        return {
            "strategy": "scale_fill",
            "crop_x": 0,
            "crop_w": src_w,
            "crop_h": src_h,
            "src_w": src_w,
            "src_h": src_h,
        }

    crop_w = int(round(src_h * target_ar))
    crop_w = min(crop_w, src_w)
    if crop_w % 2 == 1:
        crop_w -= 1

    if mode != "smart_face":
        cap.release()
        return {
            "strategy": mode if mode in ("center_crop", "blur_bg") else fallback_mode,
            "crop_x": (src_w - crop_w) // 2,
            "crop_w": crop_w,
            "crop_h": src_h,
            "src_w": src_w,
            "src_h": src_h,
        }

    cascade = _load_face_cascade()
    if cascade is None:
        cap.release()
        print(f"[reframer] OpenCV CascadeClassifier unavailable -> using {fallback_mode}.")
        return {
            "strategy": fallback_mode,
            "crop_x": (src_w - crop_w) // 2,
            "crop_w": crop_w,
            "crop_h": src_h,
            "src_w": src_w,
            "src_h": src_h,
        }

    duration = max(0.5, end_sec - start_sec)
    n_samples = min(45, max(8, int(duration * 1.5)))
    sample_times = [start_sec + (duration * i / max(1, n_samples - 1)) for i in range(n_samples)]

    face_centers_x: list[float] = []
    multi_face_hits = 0
    for t in sample_times:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        scale = 640.0 / src_w if src_w > 640 else 1.0
        small = cv2.resize(frame, (int(src_w * scale), int(src_h * scale)))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(28, 28))
        if len(faces) == 1:
            fx, _, fw, _ = faces[0]
            face_centers_x.append((fx + fw / 2.0) / scale)
        elif len(faces) >= 2:
            multi_face_hits += 1
            faces_sorted = sorted(faces, key=lambda b: b[2] * b[3], reverse=True)
            fx, _, fw, _ = faces_sorted[0]
            face_centers_x.append((fx + fw / 2.0) / scale)

    cap.release()

    hit_ratio = len(face_centers_x) / max(1, len(sample_times))
    if hit_ratio < 0.25:
        return {
            "strategy": fallback_mode,
            "crop_x": (src_w - crop_w) // 2,
            "crop_w": crop_w,
            "crop_h": src_h,
            "src_w": src_w,
            "src_h": src_h,
            "face_hit_ratio": round(hit_ratio, 2),
        }

    face_centers_x.sort()
    median_x = face_centers_x[len(face_centers_x) // 2]
    if (multi_face_hits / max(1, len(sample_times))) > 0.55 and fallback_mode == "blur_bg":
        return {
            "strategy": "blur_bg",
            "crop_x": (src_w - crop_w) // 2,
            "crop_w": crop_w,
            "crop_h": src_h,
            "src_w": src_w,
            "src_h": src_h,
            "face_hit_ratio": round(hit_ratio, 2),
        }

    crop_x = int(round(median_x - crop_w / 2.0))
    crop_x = max(0, min(src_w - crop_w, crop_x))
    if crop_x % 2 == 1:
        crop_x = max(0, crop_x - 1)

    return {
        "strategy": "face_crop",
        "crop_x": crop_x,
        "crop_w": crop_w,
        "crop_h": src_h,
        "src_w": src_w,
        "src_h": src_h,
        "face_hit_ratio": round(hit_ratio, 2),
    }
