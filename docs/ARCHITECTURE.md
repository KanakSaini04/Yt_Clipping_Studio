# Architecture — Yt_Clipping

## Pipeline Flow
```
[URL or Built-in trending.py (3 daily English videos)]
            │
            ▼
   src/downloader.py      (yt-dlp -> work/<video_key>/source.mp4 + source_info.json)
            │
            ▼
   src/transcriber.py     (FFmpeg 16kHz WAV -> numpy float32 -> faster-whisper CUDA/CPU int8)
            │
            ▼
   src/hook_scorer.py     (Local hook/energy scorer + optional Gemini/Ollama refinement)
            │
            ▼
   src/reframer.py        (OpenCV Haar face crop with median smoothing / blur_bg fallback)
            │
            ▼
   src/captions.py        (Word-level karaoke captions.ass + companion captions.srt)
            │
            ▼
   src/renderer.py        (FFmpeg 1080x1920 30fps, H.264, hook banner, -14 LUFS loudnorm)
            │
            ▼
   src/metadata.py        (thumbnail.png, metadata.json, upload_kit.md -> output/<video_key>/)
```

## Module Map
| File | Responsibility |
| --- | --- |
| `run_clipper.py` | Main CLI entry point (built-in daily trending mode + manual URL mode) |
| `trending.py` | Daily `yt-dlp` (`ytsearch`) finder across games, podcast, tech, finance, news |
| `reference.py` | Top 3 high-view clipping channel benchmarks (JRE Clips, Asmongold Clips, Lex Clips) |
| `connect_youtube.py` | Browser OAuth flow and channel verification |
| `upload_youtube.py` | Uploads `clip_XX` bundle (`private` default) + thumbnail |
| `analytics.py` | YouTube Data API + Analytics API 30-day report (`work/analytics_report.*`) |
| `handle_comments.py` | Spam-filtered comment responder (dry-run default, `--post` to reply) |
| `config.json` | Centralized resolution, Whisper, clipping, caption, hook, and audio settings |
| `src/youtube_client.py` | Shared OAuth helper verifying all 4 scopes directly from `secrets/token.json` |

## Directories
- `secrets/` (gitignored) — `youtube_client_secret.json` and `token.json` (separate from `BrainBounce_yt`).
- `work/` (gitignored) — Cached downloads, WAV audio, transcripts, trending reports, analytics, replied comment IDs.
- `output/` (gitignored) — Ready-to-upload Shorts bundles grouped by `<video_key>/clip_XX/`.
