# Security Policy

## Local-Only Design

Agent_GUI is designed strictly for **local, single-user Windows 11 desktop automation**:

- FastAPI binds to `127.0.0.1:8765` by default — **do not** expose port `8765` to the public internet without adding authentication and TLS.
- Browser remote debugging (`127.0.0.1:9222`) must remain loopback-only.
- Local Ollama (`127.0.0.1:11434`) runs offline and loopback-only.
- No cloud telemetry, analytics, or external uploads are performed by Agent_GUI.

## Defense-in-Depth Safety Controls

1. **`dry_run: true` by default** — Mutating actions (mouse, keyboard, `hands.window_action`, terminal, clipboard write, `files.write`, process termination, TTS, `system.notify`, `system.volume`, browser launch/open/close/`eval_js`/`click_selector`, `macro.save`, `macro.delete`) are blocked until explicitly enabled.
2. **Global kill switch (`F12`)** — Immediately sets `killed = true` and blocks all further mutating actions across FastAPI, MCP, the File-Queue Bridge, and active `macro.replay` runs.
3. **PyAutoGUI fail-safe** — Slamming the mouse to the top-left corner `(0, 0)` aborts cursor control.
4. **Input validation & anti-recursion** — Explicit validation on shells (`powershell` / `cmd`), event log names (`Application` / `System` / `Setup`), URL schemes (`http://` / `https://`), window actions (`minimize` / `maximize` / `restore` / `close`), volume actions (`mute` / `up` / `down`), macro names (`^[a-zA-Z0-9_-]{1,64}$`), and blocking recursive `macro.replay`.
5. **No shell interpolation for user text** — OCR paths, clipboard values, TTS text, and notification titles/messages are passed via environment variables rather than interpolated into PowerShell strings.
6. **Audit trail** — All actions are appended as structured JSONL records to `logs/actions.jsonl`.

## Safe Operating Rules

- Keep `dry_run: true` when testing new scripts, macros, or connecting a new AI agent.
- Review terminal commands and `browser.eval_js` expressions carefully before running in live mode.
- Never store API keys, passwords, or tokens in `config.json`, `logs/`, `work/macros/`, or `work/queue/`.
- Use `terminal.run` and `files.write` only in trusted project folders.

## Reporting a Vulnerability

If you find a security issue, open a private report with the repository maintainer (**Kanak Saini**) including reproduction steps and affected file/line details rather than posting exploit details publicly.
