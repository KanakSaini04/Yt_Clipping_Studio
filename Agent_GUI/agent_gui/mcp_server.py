"""MCP stdio server exposing Agent_GUI Eyes, Hands, and Safety tools to AI agents."""

from __future__ import annotations

from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # mcp < 2.0 fallback
    from mcp.server.fastmcp import FastMCP as MCPServer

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

mcp = MCPServer("Agent_GUI")


@mcp.tool()
def screen_capture(save: bool = True, return_base64: bool = False, max_width: int = 1280) -> dict[str, Any]:
    """Capture the Windows desktop screen."""
    return eyes.capture_screen(save=save, return_base64=return_base64, max_width=max_width)


@mcp.tool()
def get_active_window() -> dict[str, Any]:
    """Get title and bounds of the active window."""
    return eyes.get_active_window()


@mcp.tool()
def list_ui_elements(limit: int = 80) -> dict[str, Any]:
    """List clickable UI Automation elements in the active window."""
    return eyes.list_ui_elements(limit=limit)


@mcp.tool()
def read_screen_ocr(image_path: str | None = None) -> dict[str, Any]:
    """Read visible screen text with bounding boxes using built-in offline Windows 11 OCR."""
    return eyes.read_text_ocr(image_path=image_path)


@mcp.tool()
def find_text_on_screen(query: str, exact: bool = False) -> dict[str, Any]:
    """Find text on screen via OCR bounding boxes and return desktop click coordinates."""
    return eyes.find_text(query=query, exact=exact)


@mcp.tool()
def mouse_move(x: int, y: int, duration: float = 0.2) -> dict[str, Any]:
    """Move mouse cursor to (x, y). Respects dry_run and kill switch."""
    return hands.move_mouse(x, y, duration=duration)


@mcp.tool()
def mouse_click(x: int | None = None, y: int | None = None, button: str = "left", clicks: int = 1) -> dict[str, Any]:
    """Click mouse at (x, y) or current cursor position."""
    return hands.click(x=x, y=y, button=button, clicks=clicks)


@mcp.tool()
def find_and_click(
    text: str,
    button: str = "left",
    clicks: int = 1,
    exact: bool = False,
    match_index: int = 0,
) -> dict[str, Any]:
    """Find text on screen using OCR bounding boxes and click its center. Respects dry_run and kill switch."""
    found = eyes.find_text(query=text, exact=exact)
    if not found.get("ok"):
        return {"executed": False, "status": "ocr_error", "query": text, "error": found.get("error")}
    matches = found.get("matches", [])
    if not matches:
        return {"executed": False, "status": "not_found", "query": text, "match_count": 0}
    idx = max(0, min(match_index, len(matches) - 1))
    target = matches[idx]
    click_res = hands.click(x=target["center_x"], y=target["center_y"], button=button, clicks=clicks)
    return {
        **click_res,
        "query": text,
        "match_count": len(matches),
        "match_index": idx,
        "target": target,
    }


@mcp.tool()
def mouse_drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.4) -> dict[str, Any]:
    """Drag mouse from (x1, y1) to (x2, y2)."""
    return hands.drag(x1, y1, x2, y2, duration=duration)


@mcp.tool()
def mouse_scroll(clicks: int, x: int | None = None, y: int | None = None) -> dict[str, Any]:
    """Scroll vertically (positive=up, negative=down)."""
    return hands.scroll(clicks=clicks, x=x, y=y)


@mcp.tool()
def type_text(text: str, interval: float = 0.02) -> dict[str, Any]:
    """Type text using the keyboard."""
    return hands.type_text(text=text, interval=interval)


@mcp.tool()
def press_hotkey(keys: list[str]) -> dict[str, Any]:
    """Press a key or hotkey combination, e.g. ['ctrl', 'c']."""
    return hands.press_hotkey(keys=keys)


@mcp.tool()
def focus_window(title_contains: str) -> dict[str, Any]:
    """Bring a window matching title_contains to the front."""
    return hands.focus_window(title_contains=title_contains)


@mcp.tool()
def run_powershell(command: str, cwd: str | None = None, timeout: int = 30) -> dict[str, Any]:
    """Run a PowerShell command and return stdout/stderr/exit_code. Respects dry_run and kill switch."""
    return terminal.run_command(command, shell="powershell", cwd=cwd, timeout=timeout)


@mcp.tool()
def run_cmd(command: str, cwd: str | None = None, timeout: int = 30) -> dict[str, Any]:
    """Run a CMD command and return stdout/stderr/exit_code. Respects dry_run and kill switch."""
    return terminal.run_command(command, shell="cmd", cwd=cwd, timeout=timeout)


@mcp.tool()
def open_terminal(shell: str = "powershell", cwd: str | None = None, command: str | None = None) -> dict[str, Any]:
    """Open a visible PowerShell or CMD window on the desktop. Respects dry_run and kill switch."""
    return terminal.open_terminal(shell=shell, cwd=cwd, command=command)


@mcp.tool()
def media_info(file_path: str) -> dict[str, Any]:
    """Inspect local video/audio metadata (duration, resolution, FPS, codecs, channels) via ffprobe."""
    return media.get_info(file_path)


@mcp.tool()
def extract_video_frames(
    file_path: str,
    interval_sec: float = 2.0,
    max_frames: int = 8,
    max_width: int = 1280,
) -> dict[str, Any]:
    """Extract keyframe PNG images from a local video using ffmpeg."""
    return media.extract_frames(
        file_path,
        interval_sec=interval_sec,
        max_frames=max_frames,
        max_width=max_width,
    )


@mcp.tool()
def audio_peak_stats(file_path: str) -> dict[str, Any]:
    """Compute audio mean and peak volume (dB) for a local audio/video file via ffmpeg."""
    return media.audio_stats(file_path)


@mcp.tool()
def clipboard_get() -> dict[str, Any]:
    """Read raw text from the Windows clipboard."""
    return system.clipboard_get()


@mcp.tool()
def clipboard_set(text: str) -> dict[str, Any]:
    """Write text to the Windows clipboard. Respects dry_run and kill switch."""
    return system.clipboard_set(text)


@mcp.tool()
def list_monitors() -> dict[str, Any]:
    """List physical monitors and their desktop bounds."""
    return system.list_monitors()


@mcp.tool()
def sample_pixel(x: int, y: int) -> dict[str, Any]:
    """Sample exact RGB and Hex color at screen coordinate (x, y)."""
    return system.sample_pixel(x, y)


@mcp.tool()
def screen_diff(before_path: str, after_path: str) -> dict[str, Any]:
    """Compare two screenshot PNGs and report whether the screen changed."""
    return system.screen_diff(before_path, after_path)


@mcp.tool()
def list_processes(limit: int = 25, name_filter: str | None = None) -> dict[str, Any]:
    """List top running Windows processes by memory usage."""
    return system.list_processes(limit=limit, name_filter=name_filter)


@mcp.tool()
def kill_process(pid: int) -> dict[str, Any]:
    """Force-stop a process by PID. Respects dry_run and kill switch."""
    return system.kill_process(pid)


@mcp.tool()
def system_stats() -> dict[str, Any]:
    """Get live CPU percentage and RAM usage."""
    return system.system_stats()


@mcp.tool()
def read_event_logs(log_name: str = "Application", level: str = "Error", limit: int = 15) -> dict[str, Any]:
    """Read recent Windows Event Log entries for crash/error triage."""
    return system.read_event_logs(log_name=log_name, level=level, limit=limit)


@mcp.tool()
def git_status(repo_dir: str) -> dict[str, Any]:
    """Inspect short git status for a local repository folder."""
    return system.git_status(repo_dir)


@mcp.tool()
def speak(text: str) -> dict[str, Any]:
    """Speak a notification out loud using offline Windows TTS. Respects dry_run and kill switch."""
    return system.speak(text)


@mcp.tool()
def browser_status() -> dict[str, Any]:
    """Check whether a local Chromium browser remote-debugging port (default 9222) is reachable."""
    return browser.status()


@mcp.tool()
def browser_list_tabs() -> dict[str, Any]:
    """List open tabs (id, title, url) in the local Chromium browser."""
    return browser.list_tabs()


@mcp.tool()
def browser_open_url(url: str) -> dict[str, Any]:
    """Open a new browser tab at url. Respects dry_run and kill switch."""
    return browser.open_url(url)


@mcp.tool()
def browser_close_tab(tab_id: str) -> dict[str, Any]:
    """Close an open browser tab by ID. Respects dry_run and kill switch."""
    return browser.close_tab(tab_id)


@mcp.tool()
def browser_eval_js(expression: str, tab_id: str | None = None, await_promise: bool = True) -> dict[str, Any]:
    """Evaluate JavaScript in a Chromium tab via CDP. Respects dry_run and kill switch."""
    return browser.eval_js(expression, tab_id=tab_id, await_promise=await_promise)


@mcp.tool()
def browser_read_text(selector: str | None = None, tab_id: str | None = None, max_chars: int = 8000) -> dict[str, Any]:
    """Read visible text from a Chromium tab body or CSS selector (read-only)."""
    return browser.read_text(selector=selector, tab_id=tab_id, max_chars=max_chars)


@mcp.tool()
def browser_click_selector(selector: str, tab_id: str | None = None) -> dict[str, Any]:
    """Scroll an element matching a CSS selector into view and click it. Respects dry_run and kill switch."""
    return browser.click_selector(selector, tab_id=tab_id)


@mcp.tool()
def brain_status() -> dict[str, Any]:
    """Check whether local Ollama is running and list installed offline models."""
    return brain.status()


@mcp.tool()
def brain_ask(prompt: str, system: str | None = None, model: str | None = None, json_mode: bool = False) -> dict[str, Any]:
    """Ask the local offline Ollama model a question (0 cloud tokens)."""
    return brain.ask(prompt, system=system, model=model, json_mode=json_mode)


@mcp.tool()
def brain_choose_ocr_target(goal: str, image_path: str | None = None, model: str | None = None, max_lines: int = 80) -> dict[str, Any]:
    """Use the local offline Ollama model to choose the best OCR element matching goal."""
    ocr_res = eyes.read_text_ocr(image_path=image_path)
    if not ocr_res.get("ok"):
        return ocr_res
    return brain.choose_ocr_target(goal, ocr_res.get("lines", []), model=model, max_lines=max_lines)


@mcp.tool()
def brain_look(prompt: str = "Describe what you see on this screen concisely.", image_path: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Analyze a screenshot or image file offline with a local Ollama vision model (e.g., qwen2.5vl:3b)."""
    target = image_path
    if not target:
        cap = eyes.capture_screen(save=True, return_base64=False)
        target = cap["path"]
    return brain.look(prompt, target, model=model)


@mcp.tool()
def wait_for_text(query: str, timeout_sec: float = 10.0, poll_sec: float = 0.5, exact: bool = False) -> dict[str, Any]:
    """Poll OCR until query appears on screen or timeout_sec elapses."""
    return eyes.wait_for_text(query, timeout_sec=timeout_sec, poll_sec=poll_sec, exact=exact)


@mcp.tool()
def wait_for_window(title_substring: str, timeout_sec: float = 10.0, poll_sec: float = 0.5) -> dict[str, Any]:
    """Poll open windows until a title containing title_substring appears or timeout_sec elapses."""
    return eyes.wait_for_window(title_substring, timeout_sec=timeout_sec, poll_sec=poll_sec)


@mcp.tool()
def find_image(template_path: str, image_path: str | None = None, threshold: float = 0.85, max_matches: int = 5) -> dict[str, Any]:
    """Find a PNG/image template on screen (OpenCV if installed, Pillow fallback)."""
    return eyes.find_image(template_path, image_path=image_path, threshold=threshold, max_matches=max_matches)


@mcp.tool()
def system_notify(title: str, message: str) -> dict[str, Any]:
    """Show a local Windows tray balloon notification. Respects dry_run and kill switch."""
    return system.notify(title, message)


@mcp.tool()
def system_volume(action: str = "mute", steps: int = 5) -> dict[str, Any]:
    """Control Windows master volume (mute, up, down). Respects dry_run and kill switch."""
    return system.volume(action, steps=steps)


@mcp.tool()
def file_search(root_dir: str = ".", pattern: str = "*", extension: str | None = None, modified_within_days: float | None = None, max_results: int = 50) -> dict[str, Any]:
    """Search local files by glob pattern, extension, and modified age (read-only)."""
    return system.file_search(root_dir, pattern=pattern, extension=extension, modified_within_days=modified_within_days, max_results=max_results)


@mcp.tool()
def window_action(title_contains: str, action: str = "restore") -> dict[str, Any]:
    """Minimize, maximize, restore, or close a window matching title_contains. Respects dry_run and kill switch."""
    return hands.window_action(title_contains, action)


@mcp.tool()
def browser_launch(url: str | None = None, remote_debugging: bool = False) -> dict[str, Any]:
    """Launch the preferred installed browser (Brave -> Chrome -> Edge -> Firefox). Respects dry_run and kill switch."""
    return browser.launch_browser(url=url, remote_debugging=remote_debugging)


@mcp.tool()
def env_check() -> dict[str, Any]:
    """Check installed local CLI tools (git, ffmpeg, ffprobe, ollama, node, browsers)."""
    return system.env_check()


@mcp.tool()
def file_read(path: str, start_line: int | None = None, end_line: int | None = None, max_chars: int = 16000) -> dict[str, Any]:
    """Read a local UTF-8 text file with optional 1-indexed line slicing (read-only)."""
    return system.file_read(path, start_line=start_line, end_line=end_line, max_chars=max_chars)


@mcp.tool()
def file_write(path: str, content: str, append: bool = False) -> dict[str, Any]:
    """Write or append UTF-8 text to a local file. Respects dry_run and kill switch."""
    return system.file_write(path, content, append=append)


@mcp.tool()
def brain_summarize_logs(limit: int = 30, model: str | None = None) -> dict[str, Any]:
    """Summarize recent Agent_GUI action logs offline using local Ollama."""
    logs = safety.read_logs(limit=limit)
    return brain.summarize_logs(logs, model=model)


@mcp.tool()
def macro_save(name: str, steps: list[dict[str, Any]], description: str = "") -> dict[str, Any]:
    """Save a reusable sequence of Agent_GUI actions as a JSON macro. Respects dry_run and kill switch."""
    return macros.save(name, steps, description=description)


@mcp.tool()
def macro_list() -> dict[str, Any]:
    """List all saved Agent_GUI macros."""
    return macros.list_macros()


@mcp.tool()
def macro_get(name: str) -> dict[str, Any]:
    """Read a saved macro's steps by name."""
    return macros.get(name)


@mcp.tool()
def macro_delete(name: str) -> dict[str, Any]:
    """Delete a saved macro by name. Respects dry_run and kill switch."""
    return macros.delete(name)


@mcp.tool()
def macro_replay(name: str, stop_on_error: bool = True) -> dict[str, Any]:
    """Replay a saved macro sequentially via a temporary FileQueueBridge dispatcher."""
    from .bridge import FileQueueBridge

    b = FileQueueBridge(cfg, safety, eyes, hands, terminal, media, system, browser, brain, macros)
    return macros.replay(name, b.dispatch, stop_on_error=stop_on_error)


@mcp.tool()
def safety_status() -> dict[str, Any]:
    """Check dry_run, kill-switch status, and action log location."""
    return safety.status()


@mcp.tool()
def set_dry_run(enabled: bool) -> dict[str, Any]:
    """Enable or disable dry_run preview mode."""
    return safety.set_dry_run(enabled)


@mcp.tool()
def get_action_log(limit: int = 30) -> list[dict[str, Any]]:
    """Read recent logged GUI actions."""
    return safety.read_logs(limit=limit)


if __name__ == "__main__":
    mcp.run()
