"""Main CLI entry point for Yt_Clipping.

Usage:
    python run_clipper.py                                        # auto-find 3 daily trending English videos & clip
    python run_clipper.py --daily --category podcast             # auto-find & clip from one niche
    python run_clipper.py "https://www.youtube.com/watch?v=ID"   # clip a specific URL
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.captions import generate_captions
from src.config import OUTPUT_DIR, ensure_dirs, load_config
from src.downloader import download_source
from src.enrichment import enrich_clip
from src.hook_scorer import select_viral_clips
from src.metadata import generate_metadata_bundle
from src.reframer import analyze_crop_plan
from src.renderer import render_clip
from src.transcriber import transcribe_video
from trending import CATEGORY_QUERIES, _load_used, _save_report, _save_used, find_daily_trending


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Auto-find daily trending videos or pass a URL, score viral hooks with Whisper + AI, and render 9:16 Shorts."
    )
    parser.add_argument("url", nargs="?", default=None, help="YouTube, Twitch, or Kick video URL (omit to auto-pick 3 daily trending videos)")
    parser.add_argument("--daily", action="store_true", help="Auto-find daily trending English videos (default when no URL is given)")
    parser.add_argument("--daily-count", type=int, default=3, help="How many daily trending videos to clip (default: 3)")
    parser.add_argument("--category", choices=list(CATEGORY_QUERIES.keys()), default=None, help="Limit daily trending search to one category")
    parser.add_argument("--clips", type=int, default=None, help="Number of viral clips per video (default from config.json)")
    parser.add_argument("--model", type=str, default=None, help="Whisper model size: tiny, base, small, medium")
    parser.add_argument("--scoring", choices=["local", "hybrid", "llm"], default=None, help="Hook scoring mode")
    parser.add_argument("--reframe", choices=["smart_face", "center_crop", "blur_bg"], default=None, help="Reframing mode")
    parser.add_argument("--ratio", choices=["9:16", "4:5", "1:1", "16:9"], default=None, help="Output aspect ratio (default from config.json)")
    parser.add_argument("--4k", dest="upscale_4k", action="store_true", help="Enable smart 4K upscaling (denoise + lanczos + unsharp)")
    parser.add_argument("--no-banner", action="store_true", help="Disable top hook banner in first 2.8s")
    parser.add_argument("--force", action="store_true", help="Re-download and re-transcribe ignoring caches")
    return parser.parse_args()


def process_url(url: str, cfg: dict, force: bool = False) -> Path | None:
    print(f"\n[1/5] Downloading source via yt-dlp: {url}")
    source_meta = download_source(url, cfg, force=force)
    video_path = Path(source_meta["video_path"])
    job_dir = Path(source_meta["job_dir"])
    print(f"      Source: {source_meta['title']} ({source_meta['duration']:.1f}s)")

    print("[2/5] Transcribing with faster-whisper (word-level timestamps)...")
    transcript = transcribe_video(video_path, job_dir, cfg, force=force)
    print(f"      Language: {transcript['language']} | Words: {len(transcript['words'])}")

    print("[3/5] Scoring viral hooks & retention moments...")
    clips = select_viral_clips(transcript, source_meta, cfg)
    if not clips:
        print("      No qualifying clips found. Try lowering clipping.min_duration_sec in config.json.", file=sys.stderr)
        return None

    print(f"      Selected {len(clips)} clip(s):")
    for idx, c in enumerate(clips, start=1):
        print(f"        #{idx}: {c['start']:.1f}s-{c['end']:.1f}s ({c['duration']:.1f}s) | Score {c['score']} | {c['hook_title']}")

    batch_dir = OUTPUT_DIR / source_meta["video_key"]
    batch_dir.mkdir(parents=True, exist_ok=True)
    summary: list[dict] = []

    for idx, clip in enumerate(clips, start=1):
        clip_dir = batch_dir / f"clip_{idx:02d}"
        clip_dir.mkdir(parents=True, exist_ok=True)
        print(f"[4/5] Analyzing 9:16 crop & captions for clip_{idx:02d}...")
        crop_plan = analyze_crop_plan(video_path, clip["start"], clip["end"], cfg)
        if cfg["reframe"]["mode"] == "blur_bg":
            crop_plan["strategy"] = "blur_bg"
        srt_path, ass_path = generate_captions(transcript, clip, clip_dir, cfg)
        enrichment = enrich_clip(clip, source_meta, job_dir, cfg)
        broll_info = f", b-roll: {enrichment['broll'][0]['query']}" if enrichment.get("broll") else ""
        bgm_info = f", bgm: {Path(enrichment['bgm_path']).name}" if enrichment.get("bgm_path") else ""

        out_mp4 = clip_dir / f"clip_{idx:02d}.mp4"
        print(f"[5/5] Rendering {out_mp4.name} ({crop_plan['strategy']}, mood: {enrichment['emotion']}{bgm_info}{broll_info})...")
        render_clip(video_path, clip, crop_plan, ass_path, out_mp4, cfg, enrichment=enrichment)
        meta = generate_metadata_bundle(clip, idx, source_meta, clip_dir, out_mp4, srt_path, cfg)
        meta["emotion"] = enrichment["emotion"]
        meta["broll_used"] = [b["query"] for b in enrichment.get("broll", [])]
        meta["bgm_used"] = str(enrichment["bgm_path"]) if enrichment.get("bgm_path") else None
        summary.append(meta)

    (batch_dir / "batch_summary.json").write_text(
        json.dumps({"source": source_meta, "clips": summary}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"      Exported {len(summary)} clip bundle(s) to: {batch_dir}")
    return batch_dir


def main() -> int:
    args = parse_args()
    ensure_dirs()
    cfg = load_config()

    if args.clips is not None:
        cfg["clipping"]["target_clips"] = args.clips
    if args.model is not None:
        cfg["whisper"]["model_size"] = args.model
    if args.scoring is not None:
        cfg["scoring"]["mode"] = args.scoring
    if args.reframe is not None:
        cfg["reframe"]["mode"] = args.reframe
    if args.no_banner:
        cfg["hook_banner"]["enabled"] = False
    if args.ratio is not None:
        cfg.setdefault("output_resolution", {})["ratio"] = args.ratio
    if args.upscale_4k:
        cfg.setdefault("upscale", {})["enabled"] = True

    ratio_map = {
        "9:16": (1080, 1920),
        "4:5": (1080, 1350),
        "1:1": (1080, 1080),
        "16:9": (1920, 1080),
    }
    res_cfg = cfg.setdefault("output_resolution", {})
    ratio = str(res_cfg.get("ratio", "16:9"))
    bw, bh = ratio_map.get(ratio, (1920, 1080))
    if cfg.get("upscale", {}).get("enabled", False):
        bw *= 2
        bh *= 2
    res_cfg["width"] = bw
    res_cfg["height"] = bh
    print(f"[config] Ratio: {ratio} | Output: {bw}x{bh}" + (" (smart 4K)" if cfg.get("upscale", {}).get("enabled") else ""))

    if args.url and not args.daily:
        out = process_url(args.url, cfg, force=args.force)
        return 0 if out else 1

    # Built-in daily trending mode
    print(f"[trending] Finding {args.daily_count} daily trending English video(s)...")
    picks = find_daily_trending(count=max(1, args.daily_count), category=args.category)
    if not picks:
        print("No matching English trending videos found.", file=sys.stderr)
        return 1

    _, md_path = _save_report(picks)
    for i, v in enumerate(picks, start=1):
        print(f"  {i}. [{v['category'].upper()}] {v['title']} ({v['views']:,} views) -> {v['url']}")
    print(f"[trending] Saved report: {md_path}")

    used = _load_used()
    ok_count = 0
    for v in picks:
        try:
            if process_url(v["url"], cfg, force=args.force):
                used.add(v["id"])
                ok_count += 1
        except Exception as exc:
            print(f"[error] Skipping {v['url']}: {exc}", file=sys.stderr)

    _save_used(used)
    print(f"\nDone! Processed {ok_count}/{len(picks)} daily trending video(s).")
    return 0 if ok_count > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
