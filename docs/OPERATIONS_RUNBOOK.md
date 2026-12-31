# Operations Runbook — Yt_Clipping

Working directory:
```powershell
cd C:\Users\kanak\Music\Yt_Channel\Yt_Clipping
```

## 1. Daily Auto-Clip (3 Trending English Videos)
```powershell
.\.venv\Scripts\python.exe run_clipper.py
```
Limit to one niche or count:
```powershell
.\.venv\Scripts\python.exe run_clipper.py --category podcast --daily-count 2
```

## 2. Clip a Specific URL
```powershell
.\.venv\Scripts\python.exe run_clipper.py "https://www.youtube.com/watch?v=VIDEO_ID" --clips 2
```
Flags: `--model tiny|base|small|medium`, `--scoring local|hybrid|llm`, `--reframe smart_face|center_crop|blur_bg`, `--no-banner`, `--force`.

## 3. Trending Search Only (No Rendering)
```powershell
.\.venv\Scripts\python.exe trending.py
```
Saves `work\trending_YYYY-MM-DD.md` and `.json`.

## 4. Check Reference Channels
```powershell
.\.venv\Scripts\python.exe reference.py
```

## 5. YouTube Analytics & Comments
```powershell
# Channel + last 30 days analytics
.\.venv\Scripts\python.exe analytics.py

# Preview replies (safe dry-run)
.\.venv\Scripts\python.exe handle_comments.py

# Post replies
.\.venv\Scripts\python.exe handle_comments.py --post
```

## 6. Upload (Only When Ready)
```powershell
.\.venv\Scripts\python.exe upload_youtube.py "output\<video_key>\clip_01"
```
Uploads as `private` by default. Pass `--privacy unlisted` or `--privacy public` only after reviewing the clip.

## Troubleshooting
- **PyAV `metadata_errors` error:** Fixed — `src/transcriber.py` now loads `audio_16k.wav` directly via `numpy`.
- **CUDA `cublas64_12.dll` missing:** Fixed — `src/transcriber.py` automatically falls back to CPU `int8` with zero extra downloads.
- **`insufficientPermissions` on comments:** Fixed — `src/youtube_client.py` reads saved scopes from `secrets\token.json` directly and triggers re-auth when missing. If needed, delete `secrets\token.json` and run `handle_comments.py` or `connect_youtube.py --reauth`.
- **Old `.venv` errors after folder moves:** Recreate with `C:\Users\kanak\AppData\Local\Programs\Python\Python312\python.exe -m venv .venv`.
