# PRD — Yt_Clipping

## Overview
- **Project:** `Yt_Clipping`
- **Local Path:** `C:\Users\kanak\Music\Yt_Channel\Yt_Clipping`
- **Connected Channel:** `StoryFactory_Tales` (`@storyfactory_tales`, separate OAuth token from `@BrainBounce_yt`)
- **Primary Goal:** Automatically discover daily trending English long-form videos, extract high-retention viral moments, and export ready-to-upload **9:16 YouTube Shorts** bundles with minimal manual editing.

## Target Niches
- Games
- Podcast
- Tech / AI
- Finance
- News

## Core Requirements
1. **Zero-Cost Local-First Pipeline:** Runs on Windows 11 laptop (16 GB RAM, RTX 2050 4 GB VRAM, CPU `int8` fallback) using open-source tools (`yt-dlp`, `faster-whisper`, `OpenCV`, `FFmpeg`, `Pillow`).
2. **Built-in Daily Discovery:** `run_clipper.py` with no URL runs `trending.py` to select 3 diverse English videos (3 min–4 hr, excludes Shorts & previously clipped IDs).
3. **High-Retention Formatting:**
   - 1080×1920 (9:16), 30 fps, H.264, `-14 LUFS` normalized audio.
   - Smart face-tracked crop with blurred-background fallback.
   - Word-by-word animated karaoke `.ass` captions + companion `.srt`.
   - 0–2.8s top hook banner summarizing the core tension.
4. **Complete Metadata Package:** Every clip exports `clip_XX.mp4`, `thumbnail.png`, `captions.srt`, `captions.ass`, `metadata.json`, and `upload_kit.md` (title, description, tags, pinned comment).
5. **Reference-Driven Style:** Benchmarked against `reference.py` top 3 clipping channels (**JRE Clips**, **Asmongold Clips**, **Lex Clips**).
6. **YouTube Channel Ops:** Separate OAuth token for upload (`private` default), 30-day analytics reporting, and automated comment replies (dry-run default + spam filter).

## Non-Goals
- Auto-publishing `public` videos without explicit user review.
- Storing OAuth secrets or raw media caches in Git.
