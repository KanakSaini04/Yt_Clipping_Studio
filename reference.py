r"""
Curated top 3 highest-view YouTube clipping reference channels for Yt_Clipping.

Use these channels purely for STYLE, HOOK, TITLE & PACING inspiration.
Always transform clips meaningfully (smart reframing, animated captions,
hook framing, context, and proper attribution) to comply with YouTube Shorts
originality guidelines.

Usage:
  python reference.py
  python reference.py --niche podcast
  python reference.py --niche stream
  python reference.py --niche tech
"""
from __future__ import annotations

import argparse

REFERENCES = [
    {
        "rank": 1,
        "niche": "podcast",
        "name": "JRE Clips",
        "handle": "@JREClips",
        "url": "https://www.youtube.com/@JREClips",
        "benchmark": "8.31M subs · 6.17B total views · 6,129 videos (Dec 2026)",
        "why_it_wins": [
            "Every clip is a self-contained story or controversial claim with a complete payoff.",
            "Cuts straight to the topic—no intro fluff, dead air, or channel bumper.",
            "Clean, specific curiosity titles naming the guest/topic and exact tension.",
        ],
        "apply_to_our_pipeline": [
            "Keep clipping.padding_before_sec tight (0.35s) and open directly on the claim.",
            "Require complete sentence endings so the story lands cleanly.",
            "Include speaker/source attribution in description and upload_kit.md.",
        ],
    },
    {
        "rank": 2,
        "niche": "stream",
        "name": "Asmongold Clips",
        "handle": "@AsmongoldClips",
        "url": "https://www.youtube.com/@AsmongoldClips",
        "benchmark": "1.91M subs · 4.03B total views · 4,850 videos (Dec 2026)",
        "why_it_wins": [
            "Opens on the single most provocative or emotional sentence—not the slow setup.",
            "Ultra-punchy, curiosity-gap titles ('This INSTANTLY Backfired..', 'People are not ready for this..').",
            "High-energy reaction peaks drive re-watches and comment debates.",
        ],
        "apply_to_our_pipeline": [
            "Prioritize audio-energy spikes and strong contrast words in src/hook_scorer.py.",
            "Display a bold 0-2.8s top hook banner summarizing the stakes.",
            "Use provocative, debate-starting pinned comments to spark engagement.",
        ],
    },
    {
        "rank": 3,
        "niche": "tech",
        "name": "Lex Clips",
        "handle": "@LexClips",
        "url": "https://www.youtube.com/@LexClips",
        "benchmark": "1.65M subs · 662M total views · 9,482 videos (Dec 2026)",
        "why_it_wins": [
            "Surgical topic slicing of long-form interviews into one sharp question and answer.",
            "Question-led titles that create an instant curiosity gap ('If AI kills all humans, how does it happen?').",
            "High upload consistency (multiple focused clips per source video) with clean speaker framing.",
        ],
        "apply_to_our_pipeline": [
            "Use --clips 5 or more on long podcasts/interviews to extract every distinct insight.",
            "Keep smart_face reframing enabled so the speaker stays locked center in 9:16.",
            "Pair exact word-timed karaoke captions with companion .srt for silent-autoplay retention.",
        ],
    },
]


PODCAST_STYLE_REFERENCES = [
    {
        "name": "User Podcast Short Reference",
        "handle": "@shorts/XNpZ8a-YWHE",
        "url": "https://youtube.com/shorts/XNpZ8a-YWHE",
        "layout": "Locked podcast Shorts reference URL provided by Kanak.",
    },
    {
        "name": "Luke_Gen (Clean White Podcast)",
        "handle": "@Luke_Gen",
        "url": "https://www.youtube.com/@Luke_Gen",
        "layout": "Full 9:16 vertical close-up speaker + mic crop, crisp bold white captions with thin black shadow/outline in lower-middle.",
    },
    {
        "name": "Raj Shamani Insights (Bold Yellow Podcast)",
        "handle": "@InsightsbyRajShamani",
        "url": "https://www.youtube.com/@InsightsbyRajShamani",
        "layout": "Full 9:16 tight speaker + mic close-up, bold ALL-CAPS yellow captions with thick black outline above bottom Shorts UI.",
    },
    {
        "name": "Figuring Out With Raj (Black-Bar Hook Headline)",
        "handle": "@FiguringoutWithraj-b5l",
        "url": "https://www.youtube.com/@FiguringoutWithraj-b5l",
        "layout": "Black top/bottom bars around 4:3 speaker close-up, static 2-line italic hook headline at top (green line 1 + white line 2), bold glowing green ALL-CAPS captions at bottom of frame.",
    },
]


def print_references(niche: str | None = None) -> None:
    items = REFERENCES if not niche else [r for r in REFERENCES if r["niche"] == niche]
    if not items:
        print(f"No references found for niche '{niche}'.")
        return
    for r in items:
        print(f"\n#{r['rank']} {r['name']} ({r['handle']}) [{r['niche']}]")
        print(f"   URL: {r['url']}")
        print(f"   Benchmark: {r['benchmark']}")
        print("   Why it wins:")
        for line in r["why_it_wins"]:
            print(f"     - {line}")
        print("   Apply in Yt_Clipping:")
        for line in r["apply_to_our_pipeline"]:
            print(f"     - {line}")

    if niche in (None, "podcast"):
        print("\n=== Podcast Shorts Visual Style References ===")
        for p in PODCAST_STYLE_REFERENCES:
            print(f"  - {p['name']} ({p['handle']})")
            print(f"    URL: {p['url']}")
            print(f"    Style: {p['layout']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Top 3 YouTube clipping reference channels.")
    parser.add_argument("--niche", choices=["podcast", "stream", "tech"], default=None)
    args = parser.parse_args()
    print_references(args.niche)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
