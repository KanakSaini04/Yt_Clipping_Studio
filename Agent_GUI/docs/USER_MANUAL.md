# Agent_GUI User Manual

## 1. Prerequisites

- Windows 11 with a normal desktop user session.
- Python 3.10+ installed with `.venv` created in the repo folder (tested on Python 3.12.10).
- Dependencies installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

- Optional tools (all local & free):
  - **FFmpeg & FFprobe** on `PATH` (for video info, frame extraction, and audio dB stats).
  - **Ollama** installed locally with small models (for example `phi4-mini:3.8b` for fast text/OCR decisions and `qwen2.5vl:3b` for offline screenshot vision).
  - **Chromium browser** (priority: **Brave → Chrome → Edge → Firefox**) launched with `--remote-debugging-port=9222` (for browser tab & DOM control).
  - **PyInstaller** (optional, only if building `dist/Agent_GUI.exe` with `build_exe.py`).

## 2. Starting Agent_GUI

Always launch `run_server.py` from your **real desktop PowerShell** (not a sandboxed or background shell), so Windows grants full access to screen capture, window lists, mouse, and keyboard:

```powershell
cd C:\Users\kanak\Music\Agent_GUI
.\.venv\Scripts\python.exe run_server.py
```

On startup you will see Uvicorn listening on loopback `127.0.0.1` port `8765`.

Startup automatically initializes:
1. Per-monitor High-DPI awareness.
2. Runtime directories (`logs/`, `work/captures/`, `work/media/`, `work/macros/`, `work/queue/inbox/`, `work/queue/outbox/`).
3. Local **Ollama** silently in the background (`ensure_ollama_running()`), when `ollama.auto_start` is `true` in `config.json`.
4. `SafetyGuard` with `dry_run: true` and global **`F12` kill switch**.
5. `FileQueueBridge` background watcher (**65 actions**) writing `work/queue/status.json`.
6. FastAPI REST server + live web dashboard at path `/dashboard` on `127.0.0.1:8765`.

## 3. Safety Workflow

Every mutating action (mouse, keyboard, `hands.window_action`, terminal runs, clipboard writes, `files.write`, process kills, TTS speech, `system.notify`, `system.volume`, browser launch/open/close/`eval_js`/`click_selector`, `macro.save`, `macro.delete`) is gated by `SafetyGuard`.

- **Default mode (`dry_run: true`)**: Actions are logged to `logs/actions.jsonl` and return `executed: false, status: "dry_run"` without touching your desktop.
- **Enabling live mode**: Toggle **Toggle Dry-Run** on `/dashboard`, send `POST /safety/dry-run` with `{"enabled": false}`, or drop a `safety.set_dry_run` job with `{"enabled": false}` into `work/queue/inbox/`.
- **Emergency stop (`F12`)**: Press **`F12`** anywhere on Windows to lock all mutating actions immediately (`status: "blocked_killed"`). Reset from `/dashboard` or `safety.reset`.
- **Corner fail-safe**: Moving the mouse to the top-left corner `(0, 0)` aborts active PyAutoGUI operations.
- **Audit trail**: Inspect every action in `logs/actions.jsonl`, via `/logs`, or summarize offline with `brain.summarize_logs`.

## 4. Pulling Agent_GUI Into Any Project Folder

To give any file-access AI agent full desktop control (**65 actions**) inside another project:

1. Clone or copy `Agent_GUI` into that workspace (or keep one copy and point the agent to its folder).
2. Run `.\.venv\Scripts\python.exe run_server.py` once in your normal desktop PowerShell.
3. The agent checks `work/queue/status.json` to confirm `"running": true`.
4. The agent writes a JSON file to `work/queue/inbox/<id>.json`:

```json
{
  "id": "win_01",
  "action": "eyes.windows",
  "params": { "limit": 20 }
}
```

5. `Agent_GUI` executes it inside your real desktop, deletes the inbox request file, and writes the result to `work/queue/outbox/win_01.json`.

No localhost URLs or open firewall ports are required for the File-Queue Bridge.

## 5. Using the Live Dashboard

Open path `/dashboard` on `127.0.0.1:8765` in your browser to:
- View a live auto-refreshing screenshot preview.
- Confirm current safety state (`DRY RUN`, `LIVE`, or `KILLED`).
- Toggle `dry_run`, trigger **Emergency Kill**, or **Reset Kill** with one click.
- Stream the latest 40 actions from `logs/actions.jsonl`.

## 6. Offline Eyes, OCR, Wait Helpers & Template Matching

- **Built-in Windows 11 OCR**: Uses native `Windows.Media.Ocr.OcrEngine` via PowerShell WinRT (`eyes.ocr`, `eyes.find_text`, `hands.find_and_click`) — no Tesseract required.
- **Smart wait helpers**: `eyes.wait_for_text` and `eyes.wait_for_window` poll until a label or window appears (or time out cleanly) instead of blind sleeps.
- **Icon / image template match**: `eyes.find_image` finds PNG crops on screen using OpenCV if installed, or a built-in zero-dependency Pillow fallback.

## 7. LocalBrain (Offline Ollama & Vision)

`Agent_GUI` connects directly to your local Ollama server (`127.0.0.1:11434`, zero cloud tokens):
- `brain.status` — Check connectivity and installed models.
- `brain.ask` — Fast local text/JSON prompts (default `phi4-mini:3.8b`).
- `brain.choose_ocr_target` — Picks the best OCR click target from screen lines.
- `brain.look` — Offline image/screenshot understanding (auto-selects a vision model like `qwen2.5vl:3b`).
- `brain.summarize_logs` — Summarizes recent `logs/actions.jsonl` entries in 2–4 bullets.

## 8. Browser Control (Priority Launch + CDP DOM)

Launch your highest-priority installed browser (**Brave → Chrome → Edge → Firefox**) with `browser.launch` (`remote_debugging: true`), or start Brave manually:

```powershell
& "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" --remote-debugging-port=9222
```

Once connected (`browser.status`), you can list/open/close tabs (`browser.tabs`, `browser.open`, `browser.close`) and interact directly with page DOM over the built-in stdlib WebSocket CDP client (`browser.read_text`, `browser.eval_js`, `browser.click_selector`).

## 9. Reusable Macros (`work/macros/`)

Save multi-step workflows as JSON and replay them safely through `SafetyGuard`:
- `macro.save` — Save `{name, description, steps: [{action, params}, ...]}` (recursive `macro.replay` is blocked).
- `macro.list` / `macro.get` — Inspect saved macros.
- `macro.replay` — Run steps sequentially (stops on error or active kill switch).
- `macro.delete` — Remove a saved macro.

## 10. Optional Standalone `.exe` Build

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build_exe.py
```

Outputs `dist/Agent_GUI.exe`.

## 11. Connecting to an MCP Client

Configure your local MCP client (e.g. Claude Code, Cline) to run all **61 MCP tools**:

```json
{
  "mcpServers": {
    "agent_gui": {
      "command": "C:\\Users\\kanak\\Music\\Agent_GUI\\.venv\\Scripts\\python.exe",
      "args": ["-m", "agent_gui.mcp_server"],
      "cwd": "C:\\Users\\kanak\\Music\\Agent_GUI"
    }
  }
}
```

## 12. Troubleshooting

| Issue | Cause | Fix |
|---|---|---|
| `[Errno 10048]` on port `8765` | Another `run_server.py` is already running | Close the old terminal, or find PID with `Get-NetTCPConnection -LocalPort 8765` and stop it |
| `eyes.windows` returns `[]` or mouse doesn't move | Started inside a background/sandboxed shell | Launch `run_server.py` from your normal desktop PowerShell |
| `browser.status` returns `connected: false` | Browser not launched with debug port | Start Brave/Chrome/Edge with `--remote-debugging-port=9222` |
| `media.*` reports `file_path cannot be empty` | Wrong param key | Pass `file_path` (not `path`) to `media.info`, `media.extract_frames`, and `media.audio_stats` |
| `system.screen_diff` returns permission error | Missing `before_path` / `after_path` | Pass `before_path` and `after_path` explicitly |
| `media.*` reports `ffmpeg not found` | FFmpeg missing from `PATH` | Install FFmpeg (`winget install Gyan.FFmpeg`) and restart terminal |
| `brain.look` is slow on first call | Vision model cold-loading into VRAM | Normal on first call (`~40s` for `qwen2.5vl:3b`); `ollama.timeout_sec` defaults to `120.0` |
| `dry_run` blocks actions | Safety default is active | Intentionally send `safety.set_dry_run` with `{"enabled": false}` only when ready for live actions |
