"""YouTube Channel & Shorts Analytics reporter for Yt_Clipping.

Usage:
  python analytics.py
  python analytics.py --days 30
"""
from __future__ import annotations

import argparse
import datetime as dt
import json

from src.config import WORK_DIR, ensure_dirs
from src.youtube_client import get_youtube_analytics_service, get_youtube_service


def run_analytics(days: int = 30) -> None:
    ensure_dirs()
    yt = get_youtube_service()
    ch_resp = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
    items = ch_resp.get("items", [])
    if not items:
        print("No channel found.")
        return

    ch = items[0]
    ch_id = ch["id"]
    title = ch["snippet"]["title"]
    handle = ch["snippet"].get("customUrl", "")
    stats = ch.get("statistics", {})

    end_date = dt.date.today()
    start_date = end_date - dt.timedelta(days=max(1, days))

    analytics_rows = []
    try:
        yta = get_youtube_analytics_service()
        rep = yta.reports().query(
            ids=f"channel=={ch_id}",
            startDate=start_date.isoformat(),
            endDate=end_date.isoformat(),
            metrics="views,estimatedMinutesWatched,averageViewDuration,likes,comments,subscribersGained",
        ).execute()
        analytics_rows = rep.get("rows", [])
    except Exception as exc:
        print(f"[analytics] Analytics API skipped/unavailable ({exc}).")

    # Fetch recent uploads
    uploads_pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    recent_videos = []
    pl_resp = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=15).execute()
    vids = [it["contentDetails"]["videoId"] for it in pl_resp.get("items", [])]
    if vids:
        v_resp = yt.videos().list(part="snippet,statistics,status", id=",".join(vids)).execute()
        for v in v_resp.get("items", []):
            vs = v.get("statistics", {})
            recent_videos.append(
                {
                    "id": v["id"],
                    "title": v["snippet"]["title"],
                    "privacy": v["status"]["privacyStatus"],
                    "views": int(vs.get("viewCount", 0)),
                    "likes": int(vs.get("likeCount", 0)),
                    "comments": int(vs.get("commentCount", 0)),
                }
            )

    summary = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "channel": title,
        "handle": handle,
        "subscribers": int(stats.get("subscriberCount", 0)),
        "total_views": int(stats.get("viewCount", 0)),
        "total_videos": int(stats.get("videoCount", 0)),
        "window_days": days,
        "window_metrics": analytics_rows[0] if analytics_rows else [],
        "recent_videos": recent_videos,
    }

    (WORK_DIR / "analytics_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        f"# Analytics Report — {title} ({handle})",
        f"- Subscribers: **{summary['subscribers']:,}**",
        f"- Total Views: **{summary['total_views']:,}**",
        f"- Total Videos: **{summary['total_videos']:,}**",
    ]
    if analytics_rows:
        v, mins, avg_dur, likes, cmts, subs = analytics_rows[0]
        md.append(
            f"\n## Last {days} Days\n"
            f"- Views: {int(v):,} | Watch min: {int(mins):,} | Avg view: {int(avg_dur)}s\n"
            f"- Likes: {int(likes):,} | Comments: {int(cmts):,} | Subs gained: {int(subs):,}"
        )
    if recent_videos:
        md.append("\n## Recent Videos")
        for rv in recent_videos:
            md.append(f"- **{rv['title']}** (`{rv['privacy']}`) — {rv['views']:,} views, {rv['likes']:,} likes, {rv['comments']:,} comments")

    md_path = WORK_DIR / "analytics_report.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    print("\n".join(md))
    print(f"\nSaved: {md_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Pull YouTube channel analytics.")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    run_analytics(days=args.days)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
