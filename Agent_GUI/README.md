<p align="center">
  <img src="assets/agent_gui.svg" alt="Agent_GUI Logo" width="96" height="96" />
</p>

<h1 align="center">Agent_GUI</h1>

<p align="center">
  <strong>Give any AI agent real Windows 11 eyes, hands, and an offline brain.</strong>
</p>

<p align="center">
  <code>v0.1.0</code> · <code>Non-Commercial</code> · <code>Windows 11</code> · <code>65 Actions / 61 MCP</code> · <code>Offline OCR + Ollama</code>
</p>

<p align="center">
  Local-first, zero-cost Windows 11 automation bridge with <strong>built-in offline OCR</strong>, <strong>auto-started Ollama vision/LLM</strong>, <strong>zero-dependency CDP browser DOM control</strong>, guarded terminal/file/media tools, and JSON macros.
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="docs/USER_MANUAL.md">User Manual</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="docs/API_REFERENCE.md">API Reference</a> ·
  <a href="#whats-new">What's New</a> ·
  <a href="#license">License</a>
</p>

---

## What's New

- **v0.1.0** — Complete local-first toolkit with **65 File-Queue actions**, **61 MCP tools**, FastAPI server + live `/dashboard`, offline **Windows 11 OCR**, smart wait helpers, template matching (`find_image` with Pillow fallback), priority browser launcher (**Brave → Chrome → Edge → Firefox**) + zero-dep WebSocket CDP DOM tools (`eval_js`, `read_text`, `click_selector`), auto-started **LocalBrain** (`phi4-mini:3.8b` + `qwen2.5vl:3b` vision + log summary), `notify`, `volume`, `file_search`/`read`/`write`, `env_check`, reusable JSON **Macros**, and optional `build_exe.py` packager.

## Highlights

- 👁️ **Offline Eyes & OCR** — Fast `mss` capture, window lists, Windows UI Automation, native Windows 11 OCR with word/line bounding boxes, `wait_for_text`, `wait_for_window`, and `find_image` (OpenCV if installed, zero-dep Pillow fallback).
- 🖱️ **Guarded Hands** — Mouse move/click/drag/scroll, `find_and_click`, typing, hotkeys, window focus, and `window_action` (`minimize` / `maximize` / `restore` / `close`).
- 🧠 **Offline LocalBrain (Ollama)** — Auto-started silently inside `run_server.py` (`127.0.0.1:11434`) for zero-cloud-token OCR target picking, log summaries, and screenshot vision (`qwen2.5vl:3b`).
- 🌐 **Priority Browser & CDP DOM** — Launches **Brave → Chrome → Edge → Firefox**, plus a zero-dependency RFC 6455 WebSocket CDP client for `eval_js`, `read_text`, and `click_selector`.
- 🛠️ **Terminal, Media, Files & Macros** — Guarded PowerShell/CMD, `ffmpeg`/`ffprobe` video info/frames/audio dB stats, `notify`, `volume`, `env_check`, local file search/read/write, and reusable JSON macro `save`/`list`/`get`/`delete`/`replay`.
- 🛡️ **Built-In Safety** — `dry_run: true` by default, global **`F12` kill switch**, top-left `(0, 0)` mouse fail-safe, loopback-only binding, env-var passing, and `logs/actions.jsonl` audit trail.
- 🔄 **Works With Any Agent** — Use the **File-Queue Bridge** (`work/queue/inbox/*.json` → `outbox/*.json`, zero HTTP URLs needed), **FastAPI + `/dashboard`**, or **61 MCP tools** (Claude Code, Cline, etc.).

## How It Works

<p align="center">
  <img src="assets/architecture.svg" alt="Agent_GUI Architecture Diagram" width="100%" />
</p>

## Quick Start

1. **Create `.venv` and install dependencies:**

```powershell
cd C:\Users\kanak\Music\Agent_GUI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. **Start the bridge from your real desktop PowerShell:**

```powershell
.\.venv\Scripts\python.exe run_server.py
```

   - FastAPI server: loopback `127.0.0.1`, port `8765`
   - Live dashboard: path `/dashboard` on the running server
   - File-Queue Bridge: `work/queue/inbox/` → `work/queue/outbox/` (heartbeat: `work/queue/status.json`)
   - MCP server (stdio): `.\.venv\Scripts\python.exe -m agent_gui.mcp_server`

3. **Run the automated test suite:**

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

*(Optional)* Build a standalone `.exe` with PyInstaller:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build_exe.py
```

## Documentation

- [User Manual](docs/USER_MANUAL.md) — Setup, daily operation, pulling into any project, LocalBrain, CDP DOM, Macros, and troubleshooting.
- [API Reference](docs/API_REFERENCE.md) — Complete catalog of all **65 File-Queue actions**, **FastAPI endpoints**, **61 MCP tools**, and `config.json` keys.
- [Security Policy](SECURITY.md) — Local-only threat model, `SafetyGuard` controls, and safe operating rules.
- [Contributing Guide](CONTRIBUTING.md) — Architecture conventions and verification checklist.
- [Changelog](CHANGELOG.md) — Release history.

## Project Structure

```text
Agent_GUI/
├── assets/
│   ├── agent_gui.svg      # README logo icon
│   └── architecture.svg   # Visual architecture diagram
├── agent_gui/
│   ├── bridge.py          # File-Queue Bridge (65 actions, inbox/outbox watcher)
│   ├── browser.py         # Priority launcher + zero-dep CDP HTTP & WebSocket
│   ├── config.py          # Config loader, runtime dirs, High-DPI awareness
│   ├── eyes.py            # Screenshots, UIA, Win11 OCR, wait_*, find_image
│   ├── hands.py           # Guarded mouse, keyboard, focus, window_action
│   ├── local_brain.py     # Auto-started local Ollama (text + vision + logs)
│   ├── macro.py           # Zero-dep JSON macro save, list, get, delete, replay
│   ├── mcp_server.py      # MCP stdio server (61 tools)
│   ├── media.py           # ffmpeg/ffprobe video & audio analysis
│   ├── safety.py          # dry_run, F12 kill switch, JSONL audit log
│   ├── server.py          # FastAPI server + /dashboard live UI
│   ├── system_tools.py    # Clipboard, pixel, diff, processes, notify, volume, files
│   └── terminal.py        # Guarded PowerShell & CMD execution
├── docs/
│   ├── API_REFERENCE.md   # Full 65-action / 61-MCP reference
│   └── USER_MANUAL.md     # Step-by-step manual & troubleshooting
├── tests/
│   └── test_agent_gui.py  # Automated unittest suite (12/12 passing)
├── build_exe.py           # Optional PyInstaller standalone .exe builder
├── cli.py                 # Quick local CLI helper
├── config.json            # Host, port, safety, browser, ollama, macros config
├── run_server.py          # Main desktop server launcher
├── CHANGELOG.md           # Release notes
├── CONTRIBUTING.md        # Developer guidelines
├── LICENSE                # Personal & educational non-commercial license
└── SECURITY.md            # Security policy
```

## Requirements

- Windows 11 (64-bit)
- Python 3.10+ (tested on Python 3.12.10)
- Optional: `ffmpeg` / `ffprobe` on `PATH` for `agent_gui/media.py`
- Optional: **Ollama** installed locally (`phi4-mini:3.8b`, `qwen2.5vl:3b`) for `agent_gui/local_brain.py`
- Optional: Brave/Chrome/Edge launched with `--remote-debugging-port=9222` for `agent_gui/browser.py`

## License

Copyright (c) 2027 **Kanak Saini**. Licensed for **personal and educational (non-commercial) use only** — see [LICENSE](LICENSE) for full terms.
