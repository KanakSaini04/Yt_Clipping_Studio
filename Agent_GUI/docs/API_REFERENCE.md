# Agent_GUI API Reference

Complete reference for the **File-Queue Bridge (65 actions)**, **FastAPI REST Server**, and **MCP Server (61 tools)**.

Mutating actions are marked **[GUARDED]** and obey `dry_run`, the **`F12` kill switch**, and `logs/actions.jsonl` auditing.

---

## 1. File-Queue Envelope

**Request** (`work/queue/inbox/<id>.json`):

```json
{
  "id": "unique_id",
  "action": "eyes.find_text",
  "params": { "query": "Save", "exact": false }
}
```

**Response** (`work/queue/outbox/<id>.json`):

```json
{
  "id": "unique_id",
  "action": "eyes.find_text",
  "ok": true,
  "started_at": "2027-01-01T12:00:00+00:00",
  "finished_at": "2027-01-01T12:00:00.4+00:00",
  "result": {}
}
```

---

## 2. Full Action & Endpoint Catalog

### Core & Health
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `health` | `GET /health` | — | No |
| `logs` | `GET /logs?limit=50` | `get_action_log` | No |
| — | `GET /dashboard` | — | No |

### Safety
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `safety.status` | `GET /safety/status` | `safety_status` | No |
| `safety.set_dry_run` | `POST /safety/dry-run` | `set_dry_run` | Control |
| `safety.kill` | `POST /safety/kill` | — | Control |
| `safety.reset` | `POST /safety/reset` | — | Control |

### Eyes & Offline Windows 11 OCR
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `eyes.screen_size` | `GET /eyes/screen-size` | — | No |
| `eyes.capture` | `GET /eyes/capture` | `screen_capture` | No |
| `eyes.window` | `GET /eyes/window` | `get_active_window` | No |
| `eyes.windows` | `GET /eyes/windows` | — | No |
| `eyes.elements` | `GET /eyes/elements` | `list_ui_elements` | No |
| `eyes.ocr` | `GET /eyes/ocr` | `read_screen_ocr` | No |
| `eyes.find_text` | `GET /eyes/find-text` | `find_text_on_screen` | No |
| `eyes.wait_for_text` | `POST /eyes/wait-for-text` | `wait_for_text` | No |
| `eyes.wait_for_window` | `POST /eyes/wait-for-window` | `wait_for_window` | No |
| `eyes.find_image` | `POST /eyes/find-image` | `find_image` | No |

### Hands (Desktop Control)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `hands.move` | `POST /hands/move` | `mouse_move` | **[GUARDED]** |
| `hands.click` | `POST /hands/click` | `mouse_click` | **[GUARDED]** |
| `hands.find_and_click` | `POST /hands/find-and-click` | `find_and_click` | **[GUARDED]** |
| `hands.drag` | `POST /hands/drag` | `mouse_drag` | **[GUARDED]** |
| `hands.scroll` | `POST /hands/scroll` | `mouse_scroll` | **[GUARDED]** |
| `hands.type` | `POST /hands/type` | `type_text` | **[GUARDED]** |
| `hands.hotkey` | `POST /hands/hotkey` | `press_hotkey` | **[GUARDED]** |
| `hands.focus` | `POST /hands/focus` | `focus_window` | **[GUARDED]** |
| `hands.window_action` | `POST /hands/window-action` | `window_action` | **[GUARDED]** |

### Terminal (PowerShell & CMD)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `terminal.run` | `POST /terminal/run` | `run_powershell`, `run_cmd` | **[GUARDED]** |
| `terminal.open` | `POST /terminal/open` | `open_terminal` | **[GUARDED]** |

### Media (FFmpeg / FFprobe)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `media.info` | `POST /media/info` | `media_info` | No |
| `media.extract_frames` | `POST /media/extract-frames` | `extract_video_frames` | No |
| `media.audio_stats` | `POST /media/audio-stats` | `audio_peak_stats` | No |

### Browser (Local Chromium CDP)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `browser.launch` | `POST /browser/launch` | `browser_launch` | **[GUARDED]** |
| `browser.status` | `GET /browser/status` | `browser_status` | No |
| `browser.tabs` | `GET /browser/tabs` | `browser_list_tabs` | No |
| `browser.open` | `POST /browser/open` | `browser_open_url` | **[GUARDED]** |
| `browser.close` | `POST /browser/close` | `browser_close_tab` | **[GUARDED]** |
| `browser.eval_js` | `POST /browser/eval-js` | `browser_eval_js` | **[GUARDED]** |
| `browser.read_text` | `POST /browser/read-text` | `browser_read_text` | No |
| `browser.click_selector` | `POST /browser/click-selector` | `browser_click_selector` | **[GUARDED]** |

### LocalBrain (Offline Ollama)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `brain.status` | `GET /brain/status` | `brain_status` | No |
| `brain.ask` | `POST /brain/ask` | `brain_ask` | No |
| `brain.choose_ocr_target` | `POST /brain/choose-target` | `brain_choose_ocr_target` | No |
| `brain.look` | `POST /brain/look` | `brain_look` | No |
| `brain.summarize_logs` | `POST /brain/summarize-logs` | `brain_summarize_logs` | No |

### Clipboard & System Utilities
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `clipboard.get` | `GET /clipboard` | `clipboard_get` | No |
| `clipboard.set` | `POST /clipboard` | `clipboard_set` | **[GUARDED]** |
| `system.monitors` | `GET /system/monitors` | `list_monitors` | No |
| `system.pixel` | `GET /system/pixel` | `sample_pixel` | No |
| `system.screen_diff` | `POST /system/screen-diff` | `screen_diff` | No |
| `system.processes` | `GET /system/processes` | `list_processes` | No |
| `system.kill_process` | `POST /system/kill-process` | `kill_process` | **[GUARDED]** |
| `system.stats` | `GET /system/stats` | `system_stats` | No |
| `system.event_logs` | `GET /system/event-logs` | `read_event_logs` | No |
| `system.git_status` | `POST /system/git-status` | `git_status` | No |
| `system.speak` | `POST /system/speak` | `speak` | **[GUARDED]** |
| `system.notify` | `POST /system/notify` | `system_notify` | **[GUARDED]** |
| `system.volume` | `POST /system/volume` | `system_volume` | **[GUARDED]** |
| `system.env_check` | `GET /system/env-check` | `env_check` | No |
| `files.search` | `POST /files/search` | `file_search` | No |
| `files.read` | `POST /files/read` | `file_read` | No |
| `files.write` | `POST /files/write` | `file_write` | **[GUARDED]** |

### Macros (Save & Replay)
| File-Queue Action | FastAPI Endpoint | MCP Tool | Guarded |
|---|---|---|---|
| `macro.save` | `POST /macro/save` | `macro_save` | **[GUARDED]** |
| `macro.list` | `GET /macro/list` | `macro_list` | No |
| `macro.get` | `GET /macro/{name}` | `macro_get` | No |
| `macro.delete` | `DELETE /macro/{name}` | `macro_delete` | **[GUARDED]** |
| `macro.replay` | `POST /macro/replay` | `macro_replay` | Per-step |

---

## 3. Configuration (`config.json`)

Optional keys supported across modules (all have safe defaults):

```json
{
  "project_name": "Agent_GUI",
  "host": "127.0.0.1",
  "port": 8765,
  "safety": {
    "dry_run": true,
    "pyautogui_failsafe": true,
    "kill_switch_hotkey": "f12",
    "action_pause_sec": 0.15,
    "log_file": "logs/actions.jsonl"
  },
  "eyes": {
    "capture_dir": "work/captures",
    "default_monitor": 1,
    "max_ui_elements": 80,
    "ocr_enabled": true
  },
  "bridge": {
    "queue_dir": "work/queue",
    "poll_interval_sec": 0.2
  },
  "media": {
    "output_dir": "work/media"
  },
  "browser": {
    "priority": ["brave", "chrome", "edge", "firefox"],
    "debug_host": "127.0.0.1",
    "debug_port": 9222,
    "timeout_sec": 5.0
  },
  "ollama": {
    "auto_start": true,
    "host": "127.0.0.1",
    "port": 11434,
    "model": "phi4-mini:3.8b",
    "timeout_sec": 120.0
  },
  "macros": {
    "dir": "work/macros"
  }
}
```
