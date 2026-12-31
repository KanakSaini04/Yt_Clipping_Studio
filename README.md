# Yt_Clipping

Local-first, zero-cost YouTube / Twitch viral clipping pipeline for **StoryFactory_Tales (`@storyfactory_tales`)**, tuned for **Windows 11 / RTX 2050 (4 GB VRAM) / CPU fallback** and **9:16 YouTube Shorts / Reels**.

## Features
- **Built-in Daily Trending Search (`trending.py`):** Automatically finds 3 daily long-form English trending videos (3 min–4 hr, skips Shorts & duplicates) across **games, podcast, tech, finance, and news** when `run_clipper.py` runs without a URL.
- **Top 3 Clipping References (`reference.py`):** Benchmarks **JRE Clips**, **Asmongold Clips**, and **Lex Clips** for hooks, pacing, and titles.
- **Word-Level Transcription (`src/transcriber.py`):** `faster-whisper` (`small`, `int8`) loading `audio_16k.wav` directly via `numpy` (bypasses PyAV bugs) with automatic CUDA-to-CPU `int8` fallback.
- **Hybrid Viral Hook Scorer (`src/hook_scorer.py`):** Local retention scoring (hook phrases, curiosity questions, contrast words, pacing, audio energy peaks) + optional **Gemini API** (`GEMINI_API_KEY`) or local **Ollama** refinement.
- **Trending 9:16 Output (1080×1920, 30 fps):**
  - Smart OpenCV face-tracked crop with blurred-background fallback (`src/reframer.py`).
  - Animated word-by-word karaoke captions (`.ass` burned in, yellow `#FFE600` pop highlight) + companion `.srt` (`src/captions.py`).
  - 0–2.8s top hook banner and `-14 LUFS` loudness normalization (`src/renderer.py`).
- **Complete Upload Kit (`src/metadata.py`):** `clip_XX.mp4`, `thumbnail.png`, `captions.srt`, `captions.ass`, `metadata.json`, and `upload_kit.md`.
- **YouTube Integration (Separate Channel Token):**
  - `connect_youtube.py` — OAuth login for **StoryFactory_Tales (`@storyfactory_tales`)** (Upload + Read + Comments + Analytics).
  - `upload_youtube.py` — Uploads clip bundles as `private` by default.
  - `analytics.py` — Pulls 30-day YouTube Analytics & recent video stats to `work/analytics_report.{json,md}`.
  - `handle_comments.py` — Safe dry-run by default; skips spam/own/replied comments; posts replies with `--post`.

## Quick Start
```powershell
cd C:\Users\kanak\Music\Yt_Channel\Yt_Clipping

# Daily auto-clip (finds 3 trending English videos & clips them)
.\.venv\Scripts\python.exe run_clipper.py

# Specific URL
.\.venv\Scripts\python.exe run_clipper.py "https://www.youtube.com/watch?v=VIDEO_ID" --clips 2

# Reference channels
.\.venv\Scripts\python.exe reference.py

# Analytics & comment replies
.\.venv\Scripts\python.exe analytics.py
.\.venv\Scripts\python.exe handle_comments.py         # preview only
.\.venv\Scripts\python.exe handle_comments.py --post  # send replies

# Upload a finished clip (defaults to private)
.\.venv\Scripts\python.exe upload_youtube.py "output\<video_key>\clip_01"
```

## Documentation
- `docs/PRD.md` — Product scope, goals, and requirements
- `docs/ARCHITECTURE.md` — Module layout & data flow
- `docs/OPERATIONS_RUNBOOK.md` — Setup, daily workflow & troubleshooting
- `docs/CHANGELOG.md` — Build history
