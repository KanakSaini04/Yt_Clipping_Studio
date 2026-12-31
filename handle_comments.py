"""Automatic YouTube comment responder for Yt_Clipping.

Skips spam, own comments, and already-replied comment IDs (tracked in work/replied_comments.json).
Uses Gemini API or local Ollama if available, otherwise clean natural reply templates.

Usage:
  python handle_comments.py          # dry-run preview (safe default)
  python handle_comments.py --post   # actually post replies to YouTube
"""
from __future__ import annotations

import argparse
import json
import os
import re

import requests

from src.config import WORK_DIR, ensure_dirs
from src.youtube_client import get_youtube_service

REPLIED_FILE = WORK_DIR / "replied_comments.json"
SPAM_RE = re.compile(r"(http://|https://|telegram|whatsapp|crypto|forex|check my channel|sub4sub)", re.I)


def _load_replied() -> set[str]:
    if not REPLIED_FILE.exists():
        return set()
    try:
        return set(json.loads(REPLIED_FILE.read_text(encoding="utf-8")))
    except Exception:
        return set()


def _save_replied(ids: set[str]) -> None:
    REPLIED_FILE.write_text(json.dumps(sorted(ids), indent=2), encoding="utf-8")


def _draft_reply(comment_text: str, author: str) -> str:
    """Draft a short, human-sounding reply (Gemini -> Ollama -> template fallback)."""
    prompt = (
        f"Write ONE short friendly YouTube Shorts reply (under 15 words, no hashtags, natural tone) "
        f"to viewer '{author}' who commented: \"{comment_text[:280]}\""
    )

    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
            r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=12)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"')
                if txt:
                    return txt[:180]
        except Exception:
            pass

    try:
        r = requests.post(
            "http://localhost:11434/api/generate",
            json={"model": "llama3.2", "prompt": prompt, "stream": False},
            timeout=10,
        )
        if r.status_code == 200:
            txt = r.json().get("response", "").strip().strip('"')
            if txt:
                return txt[:180]
    except Exception:
        pass

    low = comment_text.lower()
    if "?" in comment_text:
        return "Good question! Drop a follow, I'll cover more like this soon."
    if any(w in low for w in ("agree", "true", "facts", "real", "fax", "exact")):
        return "100% — appreciate you watching!"
    if any(w in low for w in ("disagree", "wrong", "cap", "no way")):
        return "Fair take! Always cool hearing another perspective."
    return "Thanks for watching! What clip should we drop next?"


def process_comments(post: bool = False, max_replies: int = 10) -> None:
    ensure_dirs()
    yt = get_youtube_service()

    ch_resp = yt.channels().list(part="id", mine=True).execute()
    items = ch_resp.get("items", [])
    if not items:
        print("No channel found.")
        return
    my_channel_id = items[0]["id"]

    replied = _load_replied()
    threads = yt.commentThreads().list(
        part="snippet,replies",
        allThreadsRelatedToChannelId=my_channel_id,
        maxResults=50,
        order="time",
    ).execute().get("items", [])

    count = 0
    for th in threads:
        if count >= max_replies:
            break
        top = th["snippet"]["topLevelComment"]
        cid = top["id"]
        if cid in replied:
            continue

        snip = top["snippet"]
        author = snip.get("authorDisplayName", "there")
        author_cid = snip.get("authorChannelId", {}).get("value", "")
        text = snip.get("textOriginal") or snip.get("textDisplay") or ""

        # Skip own comments, spam, or threads already replied to by us
        if author_cid == my_channel_id or SPAM_RE.search(text):
            continue
        existing_replies = th.get("replies", {}).get("comments", [])
        if any(r["snippet"].get("authorChannelId", {}).get("value") == my_channel_id for r in existing_replies):
            replied.add(cid)
            continue

        reply = _draft_reply(text, author)
        print(f"\n[{author}]: {text[:120]}")
        print(f"  -> Reply: {reply}")

        if post:
            yt.comments().insert(
                part="snippet",
                body={"snippet": {"parentId": cid, "textOriginal": reply}},
            ).execute()
            replied.add(cid)
            print("  [POSTED]")
        else:
            print("  [DRY-RUN] Use --post to send.")
        count += 1

    if post:
        _save_replied(replied)

    if count == 0:
        print("No new unanswered comments found.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-reply to new YouTube comments.")
    parser.add_argument("--post", action="store_true", help="Post replies (default is safe dry-run preview)")
    parser.add_argument("--max", type=int, default=10, help="Max replies per run (default: 10)")
    args = parser.parse_args()
    process_comments(post=args.post, max_replies=args.max)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
