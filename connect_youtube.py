"""Connect and verify your separate YouTube clipping channel via OAuth.

Usage:
  python connect_youtube.py
  python connect_youtube.py --reauth
"""
from __future__ import annotations

import argparse

from src.youtube_client import get_youtube_service


def main() -> int:
    parser = argparse.ArgumentParser(description="Connect Yt_Clipping to your YouTube channel.")
    parser.add_argument("--reauth", action="store_true", help="Force a fresh browser sign-in")
    args = parser.parse_args()

    yt = get_youtube_service(force_reauth=args.reauth)
    resp = yt.channels().list(part="snippet,statistics", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        print("No YouTube channel found on the signed-in Google account.")
        return 1

    ch = items[0]
    title = ch["snippet"]["title"]
    handle = ch["snippet"].get("customUrl", "")
    stats = ch.get("statistics", {})
    print(f"Connected: {title} ({handle})")
    print(f"Subscribers: {stats.get('subscriberCount', '0')}")
    print(f"Total Views: {stats.get('viewCount', '0')}")
    print(f"Videos: {stats.get('videoCount', '0')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
