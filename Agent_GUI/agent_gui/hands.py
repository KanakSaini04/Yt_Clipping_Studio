"""Hands module: safe mouse, keyboard, hotkey, and window control gated by SafetyGuard."""

from __future__ import annotations

from typing import Any

from .safety import SafetyGuard


class Hands:
    """Executes GUI actions after passing SafetyGuard (dry-run, kill-switch, bounds check)."""

    def __init__(self, safety: SafetyGuard) -> None:
        self.safety = safety
        self._configure_pyautogui()

    def _configure_pyautogui(self) -> None:
        try:
            import pyautogui

            pyautogui.FAILSAFE = self.safety.failsafe_enabled
            pyautogui.PAUSE = self.safety.action_pause_sec
        except Exception:
            pass

    def _validate_xy(self, x: int, y: int) -> tuple[bool, str | None]:
        try:
            import pyautogui

            sw, sh = pyautogui.size()
            if x < 0 or y < 0 or x >= sw or y >= sh:
                return False, f"Coordinates ({x}, {y}) outside screen bounds {sw}x{sh}."
            return True, None
        except Exception:
            return True, None

    def move_mouse(self, x: int, y: int, duration: float = 0.2) -> dict[str, Any]:
        params = {"x": int(x), "y": int(y), "duration": float(duration)}
        ok_xy, err = self._validate_xy(params["x"], params["y"])
        if not ok_xy:
            return self.safety.log_action("move_mouse", params, False, "invalid_coords", {"error": err})
        allowed, status = self.safety.check_allowed("move_mouse", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        pyautogui.moveTo(params["x"], params["y"], duration=params["duration"])
        return self.safety.log_action("move_mouse", params, True, "ok")

    def click(
        self,
        x: int | None = None,
        y: int | None = None,
        button: str = "left",
        clicks: int = 1,
    ) -> dict[str, Any]:
        params = {"x": x, "y": y, "button": button, "clicks": int(clicks)}
        if x is not None and y is not None:
            ok_xy, err = self._validate_xy(int(x), int(y))
            if not ok_xy:
                return self.safety.log_action("click", params, False, "invalid_coords", {"error": err})
        allowed, status = self.safety.check_allowed("click", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        pyautogui.click(x=x, y=y, button=button, clicks=int(clicks))
        return self.safety.log_action("click", params, True, "ok")

    def drag(self, x1: int, y1: int, x2: int, y2: int, duration: float = 0.4, button: str = "left") -> dict[str, Any]:
        params = {"x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2), "duration": float(duration), "button": button}
        for px, py in ((params["x1"], params["y1"]), (params["x2"], params["y2"])):
            ok_xy, err = self._validate_xy(px, py)
            if not ok_xy:
                return self.safety.log_action("drag", params, False, "invalid_coords", {"error": err})
        allowed, status = self.safety.check_allowed("drag", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        pyautogui.moveTo(params["x1"], params["y1"], duration=0.1)
        pyautogui.dragTo(params["x2"], params["y2"], duration=params["duration"], button=button)
        return self.safety.log_action("drag", params, True, "ok")

    def scroll(self, clicks: int, x: int | None = None, y: int | None = None) -> dict[str, Any]:
        params = {"clicks": int(clicks), "x": x, "y": y}
        allowed, status = self.safety.check_allowed("scroll", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        pyautogui.scroll(int(clicks), x=x, y=y)
        return self.safety.log_action("scroll", params, True, "ok")

    def type_text(self, text: str, interval: float = 0.02) -> dict[str, Any]:
        params = {"text": str(text), "interval": float(interval)}
        allowed, status = self.safety.check_allowed("type_text", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        pyautogui.write(params["text"], interval=params["interval"])
        return self.safety.log_action("type_text", params, True, "ok")

    def press_hotkey(self, keys: list[str]) -> dict[str, Any]:
        clean_keys = [str(k).strip().lower() for k in keys if str(k).strip()]
        params = {"keys": clean_keys}
        if not clean_keys:
            return self.safety.log_action("press_hotkey", params, False, "invalid_args", {"error": "No keys provided."})
        allowed, status = self.safety.check_allowed("press_hotkey", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pyautogui

        if len(clean_keys) == 1:
            pyautogui.press(clean_keys[0])
        else:
            pyautogui.hotkey(*clean_keys)
        return self.safety.log_action("press_hotkey", params, True, "ok")

    def focus_window(self, title_contains: str) -> dict[str, Any]:
        params = {"title_contains": str(title_contains)}
        allowed, status = self.safety.check_allowed("focus_window", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pygetwindow as gw

        matches = [w for w in gw.getAllWindows() if title_contains.lower() in (w.title or "").lower()]
        if not matches:
            return self.safety.log_action("focus_window", params, False, "not_found")
        win = matches[0]
        try:
            if win.isMinimized:
                win.restore()
            win.activate()
            return self.safety.log_action("focus_window", params, True, "ok", {"title": win.title})
        except Exception as exc:
            return self.safety.log_action("focus_window", params, False, "error", {"error": str(exc)})

    def window_action(self, title_contains: str, action: str = "restore") -> dict[str, Any]:
        """Perform minimize, maximize, restore, or close on the first matching window (guarded)."""
        act = (action or "").strip().lower()
        needle = (title_contains or "").strip()
        params = {"title_contains": needle, "action": act}
        if not needle:
            return self.safety.log_action("window_action", params, False, "invalid_args", {"error": "title_contains cannot be empty."})
        if act not in ("minimize", "maximize", "restore", "close"):
            return self.safety.log_action("window_action", params, False, "invalid_args", {"error": "action must be minimize, maximize, restore, or close."})
        allowed, status = self.safety.check_allowed("window_action", params)
        if not allowed:
            return {"executed": False, "status": status, "params": params}
        import pygetwindow as gw

        matches = [w for w in gw.getAllWindows() if needle.lower() in (w.title or "").lower()]
        if not matches:
            return self.safety.log_action("window_action", params, False, "not_found")
        win = matches[0]
        try:
            if act == "minimize":
                win.minimize()
            elif act == "maximize":
                win.maximize()
            elif act == "restore":
                win.restore()
            elif act == "close":
                win.close()
            return self.safety.log_action("window_action", params, True, "ok", {"title": win.title, "action": act})
        except Exception as exc:
            return self.safety.log_action("window_action", params, False, "error", {"error": str(exc)})
