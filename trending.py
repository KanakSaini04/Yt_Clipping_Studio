"""Daily English trending video finder for Yt_Clipping.

Finds the top 3 trending long-form English videos daily across:
  games, podcast, tech, finance, news

Uses yt-dlp (zero API key needed), skips Shorts and already-used videos,
and saves the daily picks to work/trending_YYYY-MM-DD.{json,md}.

Usage:
  python trending.py
  python trending.py --count 3
  python trending.py --category podcast
  python trending.py --run          # auto-clip the found videos via run_clipper.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.config import PROJECT_ROOT, WORK_DIR, ensure_dirs

CATEGORY_QUERIES: dict[str, list[str]] = {
    "games": ["viral gaming news reaction", "biggest gaming moment today"],
    "podcast": ["viral podcast interview clip", "best podcast episode today"],
    "tech": ["AI tech news explained", "biggest tech announcement today"],
    "finance": ["stock market crypto finance news", "money investing podcast today"],
    "news": ["breaking world news explained", "trending news commentary today"],
}

USED_FILE = WORK_DIR / "used_trending.json"


def _load_used() -> set[str]:
    if not USED_FILE.exists():
        return set()
    try:
        return set(json.loads(USED_FILE.read_text(encoding="utf-8")))
    except Exception:
        return set()


def _save_used(used: set[str]) -> None:
    USED_FILE.write_text(json.dumps(sorted(used), indent=2), encoding="utf-8")


def _is_likely_english(title: str) -> bool:
    """Quick filter: require mostly ASCII Latin characters in the title."""
    if not title:
        return False
    ascii_chars = sum(1 for ch in title if ord(ch) < 128)
    return (ascii_chars / len(title)) >= 0.85


def _search_category(category: str, per_query: int = 8) -> list[dict[str, Any]]:
    queries = CATEGORY_QUERIES[category]
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for q in queries:
        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--flat-playlist",
            "--dump-json",
            f"ytsearch{per_query}:{q}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue

            vid = item.get("id")
            if not vid or vid in seen_ids:
                continue

            title = str(item.get("title") or "").strip()
            duration = float(item.get("duration") or 0.0)
            views = int(item.get("view_count") or 0)
            url = item.get("url") or f"https://www.youtube.com/watch?v={vid}"
            if "/shorts/" in url:
                continue
            # Keep clip-friendly long-form videos: 3 min to 4 hours
            if duration < 180 or duration > 14400:
                continue
            if not _is_likely_english(title):
                continue

            seen_ids.add(vid)
            results.append(
                {
                    "id": vid,
                    "title": title,
                    "channel": str(item.get("channel") or item.get("uploader") or "Unknown"),
                    "category": category,
                    "duration_sec": int(duration),
                    "views": views,
                    "url": f"https://www.youtube.com/watch?v={vid}" if not url.startswith("http") else url,
                }
            )
    return results


def find_daily_trending(count: int = 3, category: str | None = None) -> list[dict[str, Any]]:
    ensure_dirs()
    used = _load_used()
    categories = [category] if category else list(CATEGORY_QUERIES.keys())

    by_cat: dict[str, list[dict[str, Any]]] = {}
    for cat in categories:
        print(f"[trending] Scanning {cat}...")
        items = _search_category(cat)
        # Filter out previously picked IDs, sort by views descending
        items = [x for x in items if x["id"] not in used]
        items.sort(key=lambda x: x["views"], reverse=True)
        by_cat[cat] = items

    picks: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Round-robin top pick per category so daily picks stay diverse
    round_idx = 0
    while len(picks) < count:
        added_any = False
        for cat in categories:
            if len(picks) >= count:
                break
            pool = by_cat.get(cat, [])
            if round_idx < len(pool):
                cand = pool[round_idx]
                if cand["id"] not in seen:
                    picks.append(cand)
                    seen.add(cand["id"])
                    added_any = True
        if not added_any:
            break
        round_idx += 1

    return picks


def _fmt_dur(sec: int) -> str:
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m" if h else f"{m}m{s:02d}s"


def _save_report(picks: list[dict[str, Any]]) -> tuple[Path, Path]:
    today = dt.date.today().isoformat()
    json_path = WORK_DIR / f"trending_{today}.json"
    md_path = WORK_DIR / f"trending_{today}.md"

    json_path.write_text(
        json.dumps({"date": today, "count": len(picks), "videos": picks}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = [f"# Daily Trending Videos ({today})", ""]
    for i, v in enumerate(picks, start=1):
        lines.append(
            f"{i}. **[{v['category'].upper()}]** {v['title']}  \n"
            f"   Channel: {v['channel']} | Views: {v['views']:,} | Length: {_fmt_dur(v['duration_sec'])}  \n"
            f"   {v['url']}"
        )
    md_path.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Find 3 daily trending English videos to clip.")
    parser.add_argument("--count", type=int, default=3, help="Number of videos to pick (default: 3)")
    parser.add_argument(
        "--category",
        choices=list(CATEGORY_QUERIES.keys()),
        default=None,
        help="Search a single category only",
    )
    parser.add_argument("--mark-used", action="store_true", help="Save picked IDs so future runs skip them")
    parser.add_argument("--run", action="store_true", help="Auto-run run_clipper.py on each picked video")
    args = parser.parse_args()

    picks = find_daily_trending(count=max(1, args.count), category=args.category)
    if not picks:
        print("No matching English trending videos found.")
        return 1

    json_path, md_path = _save_report(picks)
    print(f"\nTop {len(picks)} Trending English Videos Today:")
    for i, v in enumerate(picks, start=1):
        print(f"  {i}. [{v['category'].upper()}] {v['title']}")
        print(f"     {v['channel']} | {v['views']:,} views | {_fmt_dur(v['duration_sec'])}")
        print(f"     {v['url']}")
    print(f"\nSaved: {md_path}")

    if args.mark_used or args.run:
        used = _load_used()
        used.update(v["id"] for v in picks)
        _save_used(used)

    if args.run:
        clipper = PROJECT_ROOT / "run_clipper.py"
        for v in picks:
            print(f"\n[trending] Clipping: {v['url']}")
            subprocess.run([sys.executable, str(clipper), v["url"]], check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
