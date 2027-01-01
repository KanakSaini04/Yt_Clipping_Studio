"""Local FastAPI REST bridge for Agent_GUI (Eyes, Hands, Safety, Logs)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .bridge import FileQueueBridge
from .browser import BrowserBridge
from .config import enable_dpi_awareness, ensure_runtime_dirs, load_config
from .eyes import Eyes
from .hands import Hands
from .local_brain import LocalBrain
from .macro import MacroStore
from .media import MediaTool
from .safety import SafetyGuard
from .system_tools import SystemTools
from .terminal import TerminalTool

enable_dpi_awareness()
cfg = load_config()
ensure_runtime_dirs(cfg)
safety = SafetyGuard(cfg)
safety.start_kill_switch_listener()
eyes = Eyes(cfg)
hands = Hands(safety)
terminal = TerminalTool(safety)
media = MediaTool(cfg)
system = SystemTools(safety)
browser = BrowserBridge(cfg, safety)
brain = LocalBrain(cfg)
macros = MacroStore(cfg, safety)
bridge = FileQueueBridge(cfg, safety, eyes, hands, terminal, media, system, browser, brain, macros)
bridge.start()

app = FastAPI(title="Agent_GUI Local Server", version="0.1.0")


class MoveReq(BaseModel):
    x: int
    y: int
    duration: float = 0.2


class ClickReq(BaseModel):
    x: int | None = None
    y: int | None = None
    button: str = "left"
    clicks: int = 1


class DragReq(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int
    duration: float = 0.4
    button: str = "left"


class ScrollReq(BaseModel):
    clicks: int
    x: int | None = None
    y: int | None = None


class TypeReq(BaseModel):
    text: str
    interval: float = 0.02


class HotkeyReq(BaseModel):
    keys: list[str]


class FocusReq(BaseModel):
    title_contains: str


class DryRunReq(BaseModel):
    enabled: bool


class FindClickReq(BaseModel):
    text: str
    button: str = "left"
    clicks: int = 1
    exact: bool = False
    match_index: int = 0


class TerminalRunReq(BaseModel):
    command: str
    shell: str = "powershell"
    cwd: str | None = None
    timeout: int = 30


class TerminalOpenReq(BaseModel):
    shell: str = "powershell"
    cwd: str | None = None
    command: str | None = None


@app.get("/", response_class=HTMLResponse)
def root() -> str:
    return """
    <html>
        <head><title>Agent_GUI Server</title></head>
        <body style="font-family: Arial, sans-serif; margin: 40px; background: #f4f6f9; color: #333;">
            <div style="max-width: 800px; margin: auto; background: white; padding: 30px; border-radius: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.1);">
                <h1 style="color: #2563eb;">🤖 Agent_GUI Server is Running</h1>
                <p>Welcome to the local FastAPI bridge for Agent_GUI (Eyes, Hands, Terminal, Media, System Tools, and Safety).</p>
                <h3>Quick Links:</h3>
                <ul>
                    <li><a href="/docs" target="_blank">Interactive API Docs (Swagger UI)</a></li>
                    <li><a href="/health" target="_blank">Health Check (/health)</a></li>
                    <li><a href="/eyes/capture" target="_blank">Capture Screen (/eyes/capture)</a></li>
                    <li><a href="/safety/status" target="_blank">Safety Status (/safety/status)</a></li>
                </ul>
                <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;">
                <p style="font-size: 0.9em; color: #6b7280;">Agent_GUI is active and gated by SafetyGuard.</p>
            </div>
        </body>
    </html>
    """


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "project": "Agent_GUI", "safety": safety.status()}


@app.get("/eyes/screen-size")
def screen_size() -> dict[str, int]:
    return eyes.get_screen_size()


@app.get("/eyes/capture")
def capture(save: bool = True, base64: bool = False, max_width: int = 1280) -> dict[str, Any]:
    return eyes.capture_screen(save=save, return_base64=base64, max_width=max_width)


@app.get("/eyes/window")
def active_window() -> dict[str, Any]:
    return eyes.get_active_window()


@app.get("/eyes/windows")
def list_windows(limit: int = 30) -> list[dict[str, Any]]:
    return eyes.list_windows(limit=limit)


@app.get("/eyes/elements")
def ui_elements(limit: int = 80) -> dict[str, Any]:
    return eyes.list_ui_elements(limit=limit)


@app.get("/eyes/ocr")
def ocr(image_path: str | None = None) -> dict[str, Any]:
    return eyes.read_text_ocr(image_path=image_path)


@app.get("/eyes/find-text")
def find_text(query: str, image_path: str | None = None, exact: bool = False) -> dict[str, Any]:
    return eyes.find_text(query=query, image_path=image_path, exact=exact)


@app.post("/hands/move")
def move_mouse(req: MoveReq) -> dict[str, Any]:
    return hands.move_mouse(req.x, req.y, duration=req.duration)


@app.post("/hands/click")
def click(req: ClickReq) -> dict[str, Any]:
    return hands.click(x=req.x, y=req.y, button=req.button, clicks=req.clicks)


@app.post("/hands/find-and-click")
def find_and_click(req: FindClickReq) -> dict[str, Any]:
    found = eyes.find_text(query=req.text, exact=req.exact)
    if not found.get("ok"):
        return {"executed": False, "status": "ocr_error", "query": req.text, "error": found.get("error")}
    matches = found.get("matches", [])
    if not matches:
        return {"executed": False, "status": "not_found", "query": req.text, "match_count": 0}
    idx = max(0, min(req.match_index, len(matches) - 1))
    target = matches[idx]
    click_res = hands.click(x=target["center_x"], y=target["center_y"], button=req.button, clicks=req.clicks)
    return {
        **click_res,
        "query": req.text,
        "match_count": len(matches),
        "match_index": idx,
        "target": target,
    }


@app.post("/hands/drag")
def drag(req: DragReq) -> dict[str, Any]:
    return hands.drag(req.x1, req.y1, req.x2, req.y2, duration=req.duration, button=req.button)


@app.post("/hands/scroll")
def scroll(req: ScrollReq) -> dict[str, Any]:
    return hands.scroll(clicks=req.clicks, x=req.x, y=req.y)


@app.post("/hands/type")
def type_text(req: TypeReq) -> dict[str, Any]:
    return hands.type_text(text=req.text, interval=req.interval)


@app.post("/hands/hotkey")
def hotkey(req: HotkeyReq) -> dict[str, Any]:
    return hands.press_hotkey(keys=req.keys)


@app.post("/hands/focus")
def focus(req: FocusReq) -> dict[str, Any]:
    return hands.focus_window(title_contains=req.title_contains)


@app.post("/terminal/run")
def terminal_run(req: TerminalRunReq) -> dict[str, Any]:
    return terminal.run_command(req.command, shell=req.shell, cwd=req.cwd, timeout=req.timeout)


@app.post("/terminal/open")
def terminal_open(req: TerminalOpenReq) -> dict[str, Any]:
    return terminal.open_terminal(shell=req.shell, cwd=req.cwd, command=req.command)


class MediaInfoReq(BaseModel):
    file_path: str


class MediaFramesReq(BaseModel):
    file_path: str
    interval_sec: float = 2.0
    max_frames: int = 8
    max_width: int = 1280


@app.post("/media/info")
def media_info(req: MediaInfoReq) -> dict[str, Any]:
    return media.get_info(req.file_path)


@app.post("/media/extract-frames")
def media_extract_frames(req: MediaFramesReq) -> dict[str, Any]:
    return media.extract_frames(
        req.file_path,
        interval_sec=req.interval_sec,
        max_frames=req.max_frames,
        max_width=req.max_width,
    )


@app.post("/media/audio-stats")
def media_audio_stats(req: MediaInfoReq) -> dict[str, Any]:
    return media.audio_stats(req.file_path)


class TextReq(BaseModel):
    text: str


class DiffReq(BaseModel):
    before_path: str
    after_path: str


class PidReq(BaseModel):
    pid: int


class GitStatusReq(BaseModel):
    repo_dir: str


@app.get("/clipboard")
def clipboard_get() -> dict[str, Any]:
    return system.clipboard_get()


@app.post("/clipboard")
def clipboard_set(req: TextReq) -> dict[str, Any]:
    return system.clipboard_set(req.text)


@app.get("/system/monitors")
def system_monitors() -> dict[str, Any]:
    return system.list_monitors()


@app.get("/system/pixel")
def system_pixel(x: int, y: int) -> dict[str, Any]:
    return system.sample_pixel(x, y)


@app.post("/system/screen-diff")
def system_screen_diff(req: DiffReq) -> dict[str, Any]:
    return system.screen_diff(req.before_path, req.after_path)


@app.get("/system/processes")
def system_processes(limit: int = 25, name_filter: str | None = None) -> dict[str, Any]:
    return system.list_processes(limit=limit, name_filter=name_filter)


@app.post("/system/kill-process")
def system_kill_process(req: PidReq) -> dict[str, Any]:
    return system.kill_process(req.pid)


@app.get("/system/stats")
def system_stats() -> dict[str, Any]:
    return system.system_stats()


@app.get("/system/event-logs")
def system_event_logs(log_name: str = "Application", level: str = "Error", limit: int = 15) -> dict[str, Any]:
    return system.read_event_logs(log_name=log_name, level=level, limit=limit)


@app.post("/system/git-status")
def system_git_status(req: GitStatusReq) -> dict[str, Any]:
    return system.git_status(req.repo_dir)


@app.post("/system/speak")
def system_speak(req: TextReq) -> dict[str, Any]:
    return system.speak(req.text)


class BrowserOpenReq(BaseModel):
    url: str


class BrowserCloseReq(BaseModel):
    tab_id: str


class BrowserEvalReq(BaseModel):
    expression: str
    tab_id: str | None = None
    await_promise: bool = True


class BrowserReadTextReq(BaseModel):
    selector: str | None = None
    tab_id: str | None = None
    max_chars: int = 8000


class BrowserClickSelectorReq(BaseModel):
    selector: str
    tab_id: str | None = None


@app.get("/browser/status")
def browser_status() -> dict[str, Any]:
    return browser.status()


@app.get("/browser/tabs")
def browser_tabs() -> dict[str, Any]:
    return browser.list_tabs()


@app.post("/browser/open")
def browser_open(req: BrowserOpenReq) -> dict[str, Any]:
    return browser.open_url(req.url)


@app.post("/browser/close")
def browser_close(req: BrowserCloseReq) -> dict[str, Any]:
    return browser.close_tab(req.tab_id)


@app.post("/browser/eval-js")
def browser_eval_js(req: BrowserEvalReq) -> dict[str, Any]:
    return browser.eval_js(req.expression, tab_id=req.tab_id, await_promise=req.await_promise)


@app.post("/browser/read-text")
def browser_read_text(req: BrowserReadTextReq) -> dict[str, Any]:
    return browser.read_text(selector=req.selector, tab_id=req.tab_id, max_chars=req.max_chars)


@app.post("/browser/click-selector")
def browser_click_selector(req: BrowserClickSelectorReq) -> dict[str, Any]:
    return browser.click_selector(req.selector, tab_id=req.tab_id)


class BrainAskReq(BaseModel):
    prompt: str
    system: str | None = None
    model: str | None = None
    json_mode: bool = False


class BrainTargetReq(BaseModel):
    goal: str
    image_path: str | None = None
    model: str | None = None
    max_lines: int = 80


@app.get("/brain/status")
def brain_status() -> dict[str, Any]:
    return brain.status()


@app.post("/brain/ask")
def brain_ask(req: BrainAskReq) -> dict[str, Any]:
    return brain.ask(req.prompt, system=req.system, model=req.model, json_mode=req.json_mode)


@app.post("/brain/choose-target")
def brain_choose_target(req: BrainTargetReq) -> dict[str, Any]:
    ocr_res = eyes.read_text_ocr(image_path=req.image_path)
    if not ocr_res.get("ok"):
        return ocr_res
    return brain.choose_ocr_target(req.goal, ocr_res.get("lines", []), model=req.model, max_lines=req.max_lines)


class BrainLookReq(BaseModel):
    prompt: str = "Describe what you see on this screen concisely."
    image_path: str | None = None
    model: str | None = None


class WaitTextReq(BaseModel):
    query: str
    timeout_sec: float = 10.0
    poll_sec: float = 0.5
    exact: bool = False


class WaitWindowReq(BaseModel):
    title_substring: str
    timeout_sec: float = 10.0
    poll_sec: float = 0.5


class FindImageReq(BaseModel):
    template_path: str
    image_path: str | None = None
    threshold: float = 0.85
    max_matches: int = 5


class NotifyReq(BaseModel):
    title: str = "Agent_GUI"
    message: str


class VolumeReq(BaseModel):
    action: str = "mute"
    steps: int = 5


class FileSearchReq(BaseModel):
    root_dir: str = "."
    pattern: str = "*"
    extension: str | None = None
    modified_within_days: float | None = None
    max_results: int = 50


@app.post("/brain/look")
def brain_look(req: BrainLookReq) -> dict[str, Any]:
    target = req.image_path
    if not target:
        cap = eyes.capture_screen(save=True, return_base64=False)
        target = cap["path"]
    return brain.look(req.prompt, target, model=req.model)


@app.post("/eyes/wait-for-text")
def eyes_wait_for_text(req: WaitTextReq) -> dict[str, Any]:
    return eyes.wait_for_text(req.query, timeout_sec=req.timeout_sec, poll_sec=req.poll_sec, exact=req.exact)


@app.post("/eyes/wait-for-window")
def eyes_wait_for_window(req: WaitWindowReq) -> dict[str, Any]:
    return eyes.wait_for_window(req.title_substring, timeout_sec=req.timeout_sec, poll_sec=req.poll_sec)


@app.post("/eyes/find-image")
def eyes_find_image(req: FindImageReq) -> dict[str, Any]:
    return eyes.find_image(req.template_path, image_path=req.image_path, threshold=req.threshold, max_matches=req.max_matches)


@app.post("/system/notify")
def system_notify(req: NotifyReq) -> dict[str, Any]:
    return system.notify(req.title, req.message)


@app.post("/system/volume")
def system_volume(req: VolumeReq) -> dict[str, Any]:
    return system.volume(req.action, steps=req.steps)


@app.post("/files/search")
def files_search(req: FileSearchReq) -> dict[str, Any]:
    return system.file_search(
        req.root_dir,
        pattern=req.pattern,
        extension=req.extension,
        modified_within_days=req.modified_within_days,
        max_results=req.max_results,
    )


class WindowActionReq(BaseModel):
    title_contains: str
    action: str = "restore"


class BrowserLaunchReq(BaseModel):
    url: str | None = None
    remote_debugging: bool = False


class FileReadReq(BaseModel):
    path: str
    start_line: int | None = None
    end_line: int | None = None
    max_chars: int = 16000


class FileWriteReq(BaseModel):
    path: str
    content: str
    append: bool = False


class BrainSummarizeLogsReq(BaseModel):
    limit: int = 30
    model: str | None = None


@app.post("/hands/window-action")
def hands_window_action(req: WindowActionReq) -> dict[str, Any]:
    return hands.window_action(req.title_contains, req.action)


@app.post("/browser/launch")
def browser_launch(req: BrowserLaunchReq) -> dict[str, Any]:
    return browser.launch_browser(url=req.url, remote_debugging=req.remote_debugging)


@app.get("/system/env-check")
def system_env_check() -> dict[str, Any]:
    return system.env_check()


@app.post("/files/read")
def files_read(req: FileReadReq) -> dict[str, Any]:
    return system.file_read(req.path, start_line=req.start_line, end_line=req.end_line, max_chars=req.max_chars)


@app.post("/files/write")
def files_write(req: FileWriteReq) -> dict[str, Any]:
    return system.file_write(req.path, req.content, append=req.append)


@app.post("/brain/summarize-logs")
def brain_summarize_logs(req: BrainSummarizeLogsReq) -> dict[str, Any]:
    logs = safety.read_logs(limit=req.limit)
    return brain.summarize_logs(logs, model=req.model)


class MacroSaveReq(BaseModel):
    name: str
    steps: list[dict[str, Any]]
    description: str = ""


class MacroReplayReq(BaseModel):
    name: str
    stop_on_error: bool = True


@app.post("/macro/save")
def macro_save(req: MacroSaveReq) -> dict[str, Any]:
    return macros.save(req.name, req.steps, description=req.description)


@app.get("/macro/list")
def macro_list() -> dict[str, Any]:
    return macros.list_macros()


@app.get("/macro/{name}")
def macro_get(name: str) -> dict[str, Any]:
    return macros.get(name)


@app.delete("/macro/{name}")
def macro_delete(name: str) -> dict[str, Any]:
    return macros.delete(name)


@app.post("/macro/replay")
def macro_replay(req: MacroReplayReq) -> dict[str, Any]:
    return macros.replay(req.name, bridge.dispatch, stop_on_error=req.stop_on_error)


@app.get("/safety/status")
def safety_status() -> dict[str, Any]:
    return safety.status()


@app.post("/safety/dry-run")
def set_dry_run(req: DryRunReq) -> dict[str, Any]:
    return safety.set_dry_run(req.enabled)


@app.post("/safety/kill")
def trigger_kill() -> dict[str, Any]:
    return safety.trigger_kill(reason="api")


@app.post("/safety/reset")
def reset_kill() -> dict[str, Any]:
    return safety.reset_kill()


@app.get("/logs")
def get_logs(limit: int = 50) -> list[dict[str, Any]]:
    return safety.read_logs(limit=limit)


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Agent_GUI Live Dashboard</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #0f1117; color: #e6edf3; }
    header { display: flex; align-items: center; justify-content: space-between; padding: 14px 20px; background: #161b22; border-bottom: 1px solid #30363d; }
    .brand { font-size: 18px; font-weight: 700; letter-spacing: 0.3px; }
    .badge { padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; margin-left: 10px; }
    .dry { background: #9e6a03; color: #fff; }
    .live { background: #1f6feb; color: #fff; }
    .killed { background: #da3633; color: #fff; }
    .controls button { margin-left: 8px; padding: 8px 14px; border: 1px solid #30363d; border-radius: 8px; background: #21262d; color: #e6edf3; cursor: pointer; font-weight: 600; }
    .controls button.kill { background: #da3633; border-color: #f85149; }
    .controls button.reset { background: #238636; border-color: #2ea043; }
    main { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; padding: 16px 20px; }
    .card { background: #161b22; border: 1px solid #30363d; border-radius: 10px; padding: 14px; }
    .card h2 { margin: 0 0 10px; font-size: 14px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; }
    #preview { width: 100%; border-radius: 6px; border: 1px solid #30363d; background: #010409; min-height: 200px; object-fit: contain; }
    #logs { max-height: 70vh; overflow-y: auto; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; }
    .log-row { padding: 6px 8px; border-bottom: 1px solid #21262d; }
    .ok { color: #3fb950; }
    .warn { color: #d29922; }
    .err { color: #f85149; }
  </style>
</head>
<body>
  <header>
    <div>
      <span class="brand">Agent_GUI</span>
      <span id="stateBadge" class="badge dry">LOADING</span>
    </div>
    <div class="controls">
      <button id="toggleDry">Toggle Dry-Run</button>
      <button class="reset" id="btnReset">Reset Kill</button>
      <button class="kill" id="btnKill">EMERGENCY KILL (F12)</button>
    </div>
  </header>
  <main>
    <section class="card">
      <h2>Live Screen Preview</h2>
      <img id="preview" alt="Screen preview" />
    </section>
    <section class="card">
      <h2>Recent Action Log</h2>
      <div id="logs"></div>
    </section>
  </main>
  <script>
    let currentDryRun = true;
    async function refreshStatus() {
      const s = await (await fetch('/safety/status')).json();
      currentDryRun = !!s.dry_run;
      const b = document.getElementById('stateBadge');
      if (s.killed) { b.textContent = 'KILLED'; b.className = 'badge killed'; }
      else if (s.dry_run) { b.textContent = 'DRY RUN'; b.className = 'badge dry'; }
      else { b.textContent = 'LIVE'; b.className = 'badge live'; }
    }
    async function refreshLogs() {
      const rows = await (await fetch('/logs?limit=40')).json();
      const box = document.getElementById('logs');
      box.innerHTML = rows.slice().reverse().map(r => {
        const cls = r.status === 'ok' ? 'ok' : (r.status === 'dry_run' ? 'warn' : 'err');
        return `<div class="log-row"><span class="${cls}">[${r.status}]</span> <b>${r.action}</b> ${JSON.stringify(r.params || {})}</div>`;
      }).join('');
    }
    async function refreshScreen() {
      try {
        const cap = await (await fetch('/eyes/capture?save=false&base64=true&max_width=1024')).json();
        if (cap.image_base64) document.getElementById('preview').src = 'data:image/png;base64,' + cap.image_base64;
      } catch {}
    }
    document.getElementById('toggleDry').onclick = async () => {
      await fetch('/safety/dry-run', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ enabled: !currentDryRun }) });
      refreshStatus(); refreshLogs();
    };
    document.getElementById('btnKill').onclick = async () => {
      await fetch('/safety/kill', { method: 'POST' });
      refreshStatus(); refreshLogs();
    };
    document.getElementById('btnReset').onclick = async () => {
      await fetch('/safety/reset', { method: 'POST' });
      refreshStatus(); refreshLogs();
    };
    refreshStatus(); refreshLogs(); refreshScreen();
    setInterval(() => { refreshStatus(); refreshLogs(); }, 1500);
    setInterval(refreshScreen, 3000);
  </script>
</body>
</html>
"""


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> str:
    return DASHBOARD_HTML
