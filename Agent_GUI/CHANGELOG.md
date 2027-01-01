# Changelog

All notable changes to **Agent_GUI** are documented here.

## [0.1.0] - 2027-01-01

### Added
- Core architecture: `eyes.py`, `hands.py`, `safety.py`, `config.py`, `server.py`, `mcp_server.py`, `run_server.py`, `cli.py`.
- **Offline Windows 11 OCR (`agent_gui/eyes.py`)** using `Windows.Media.Ocr.OcrEngine` via PowerShell WinRT + `AsRandomAccessStream` (no Tesseract required; `pytesseract` kept as fallback).
- **OCR Bounding Boxes & Click-by-Text** (`find_text`, `GET /eyes/find-text`, `POST /hands/find-and-click`, MCP tools `find_text_on_screen` & `find_and_click`).
- **Guarded Terminal Module (`agent_gui/terminal.py`)** supporting PowerShell & CMD execution (`terminal.run`) and visible interactive console spawning (`terminal.open`).
- **Local File-Queue Bridge (`agent_gui/bridge.py`)** watching `work/queue/inbox/*.json` → `work/queue/outbox/*.json` with `status.json` heartbeat (**65 actions total**, zero HTTP URLs required).
- **Macro Engine (`agent_gui/macro.py`)** — Zero-dependency JSON macro `save`, `list`, `get`, `delete`, and sequential `replay` obeying `SafetyGuard` on every step.
- **Standalone Packager (`build_exe.py`)** — Optional one-command PyInstaller builder for `dist/Agent_GUI.exe`.
- **LocalBrain (`agent_gui/local_brain.py`)** auto-starting local **Ollama** inside `run_server.py` (`phi4-mini:3.8b` default, `120s` timeout) for offline OCR target selection, vision `look` (`qwen2.5vl:3b`), `summarize_logs`, and zero-cloud-token prompts.
- **Media Module (`agent_gui/media.py`)** with `ffprobe`/`ffmpeg` video & audio metadata, keyframe extraction, and `volumedetect` mean/peak dB stats.
- **System & File Tools (`agent_gui/system_tools.py`)** adding clipboard get/set, monitor listing, RGB/Hex pixel picker, screenshot diff, process list/kill, system stats, Windows Event Logs, git status, offline Windows TTS, tray notifications (`notify`), master `volume` control, `env_check`, `file_search`, `file_read`, and guarded `file_write`.
- **Eyes & Hands Extras (`agent_gui/eyes.py`, `agent_gui/hands.py`)** adding `wait_for_text`, `wait_for_window`, `find_image` (OpenCV if installed, zero-dep Pillow fallback), and `window_action` (`minimize`/`maximize`/`restore`/`close`).
- **Browser Bridge (`agent_gui/browser.py`)** with priority launcher (`browser.launch`: **Brave → Chrome → Edge → Firefox**) and zero-dependency local Chromium CDP HTTP + WebSocket (`127.0.0.1:9222`) for status, tabs, open/close, `eval_js`, `read_text`, and `click_selector`.
- **High-DPI Awareness (`enable_dpi_awareness`)** enabled at startup across `run_server.py`, `server.py`, and `mcp_server.py`.
- **Live Monitoring Dashboard (`GET /dashboard`)** with live screen preview, safety badge, Dry-Run toggle, Kill/Reset buttons, and auto-refreshing action log feed.
- **Automated Unit Test Suite (`tests/test_agent_gui.py`)** using stdlib `unittest`.
- **Industrial-Level Documentation**: `README.md`, `docs/USER_MANUAL.md`, `docs/API_REFERENCE.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`.

### Fixed
- Updated `agent_gui/mcp_server.py` for `mcp 2.x` (`MCPServer` import with `FastMCP` fallback).
