# Changelog — Yt_Clipping

## 2026-12-31 — Initial Build & YouTube Integration
- Scaffolded modular clipping pipeline: `run_clipper.py`, `src/config.py`, `src/downloader.py`, `src/transcriber.py`, `src/hook_scorer.py`, `src/reframer.py`, `src/captions.py`, `src/renderer.py`, `src/metadata.py`.
- Created Python 3.12.10 `.venv` and installed all dependencies (`yt-dlp 2026.12.12`, `faster-whisper 1.2.1`, `opencv-python 5.1.0.95`, `numpy 2.6.0`, `Pillow 13.0.0`, `requests 2.34.2`, Google API client packages).
- Added `reference.py` with top 3 verified high-view clipping channels: **JRE Clips** (`@JREClips`), **Asmongold Clips** (`@AsmongoldClips`), and **Lex Clips** (`@LexClips`).
- Added `trending.py` (daily English trending search across games, podcast, tech, finance, news) and integrated it directly into `run_clipper.py`.
- Fixed `trending.py` search prefix from `ytsearchdate` to `ytsearch`.
- Connected separate YouTube channel **StoryFactory_Tales (`@storyfactory_tales`)** via `connect_youtube.py` and `src/youtube_client.py`.
- Added `upload_youtube.py` (`private` default), `analytics.py` (30-day Analytics API report), and `handle_comments.py` (spam-filtered auto-responder with dry-run default).
- Fixed `src/youtube_client.py` scope check to inspect `token.json` directly so missing `youtube.force-ssl` triggers re-auth cleanly.
- Fixed `src/transcriber.py` to load `audio_16k.wav` via `numpy` (bypassing PyAV `metadata_errors` incompatibility) and auto-fallback to CPU `int8` when `cublas64_12.dll` is unavailable.
- Added full project documentation suite: `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/OPERATIONS_RUNBOOK.md`, `docs/CHANGELOG.md`.
