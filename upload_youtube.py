"""Upload a rendered clip bundle (MP4 + metadata.json + thumbnail.png + captions.srt) to YouTube.

Usage:
  python upload_youtube.py output\\<video_key>\\clip_01
  python upload_youtube.py output\\<video_key>\\clip_01 --privacy unlisted
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from googleapiclient.http import MediaFileUpload

from src.youtube_client import get_youtube_service


def upload_clip_bundle(clip_dir: Path, privacy: str = "private") -> str:
    meta_path = clip_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Missing metadata.json in {clip_dir}")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    files = meta.get("files", {})
    video_path = clip_dir / files.get("video", "")
    thumb_path = clip_dir / files.get("thumbnail", "thumbnail.png")
    if not video_path.exists():
        raise FileNotFoundError(f"Missing video file: {video_path}")

    yt = get_youtube_service()
    body = {
        "snippet": {
            "title": str(meta["title"])[:100],
            "description": str(meta["description"])[:5000],
            "tags": list(meta.get("tags", []))[:15],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    print(f"[upload] Uploading {video_path.name} ({privacy})...")
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = req.execute()
    video_id = resp["id"]
    print(f"[upload] Uploaded: https://youtube.com/shorts/{video_id}")

    if thumb_path.exists():
        try:
            yt.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/png"),
            ).execute()
            print("[upload] Thumbnail uploaded.")
        except Exception as exc:
            print(f"[upload] Thumbnail skipped ({exc}).")

    return video_id


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a Yt_Clipping bundle to YouTube.")
    parser.add_argument("clip_dir", help="Path to output\\<video_key>\\clip_XX folder")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()

    upload_clip_bundle(Path(args.clip_dir), privacy=args.privacy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
