"""Simple CLI for testing Agent_GUI Eyes, Hands, and Safety locally."""

from __future__ import annotations

import argparse
import json

from agent_gui.config import ensure_runtime_dirs, load_config
from agent_gui.eyes import Eyes
from agent_gui.hands import Hands
from agent_gui.safety import SafetyGuard


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent_GUI local CLI")
    sub = parser.add_subparsers(dest="group", required=True)

    p_eyes = sub.add_parser("eyes")
    p_eyes.add_argument("cmd", choices=["capture", "window", "windows", "elements", "ocr", "size"])
    p_eyes.add_argument("--limit", type=int, default=30)

    p_hands = sub.add_parser("hands")
    p_hands.add_argument("cmd", choices=["click", "move", "type", "hotkey", "focus"])
    p_hands.add_argument("--x", type=int, default=None)
    p_hands.add_argument("--y", type=int, default=None)
    p_hands.add_argument("--text", type=str, default="")
    p_hands.add_argument("--keys", nargs="*", default=[])
    p_hands.add_argument("--live", action="store_true", help="Disable dry_run for this single command")

    args = parser.parse_args()
    cfg = load_config()
    ensure_runtime_dirs(cfg)
    safety = SafetyGuard(cfg)
    eyes = Eyes(cfg)
    hands = Hands(safety)

    if args.group == "eyes":
        if args.cmd == "capture":
            res = eyes.capture_screen(save=True, return_base64=False)
        elif args.cmd == "window":
            res = eyes.get_active_window()
        elif args.cmd == "windows":
            res = eyes.list_windows(limit=args.limit)
        elif args.cmd == "elements":
            res = eyes.list_ui_elements(limit=args.limit)
        elif args.cmd == "ocr":
            res = eyes.read_text_ocr()
        else:
            res = eyes.get_screen_size()
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.live:
        safety.set_dry_run(False)
    if args.cmd == "click":
        res = hands.click(x=args.x, y=args.y)
    elif args.cmd == "move":
        res = hands.move_mouse(args.x or 0, args.y or 0)
    elif args.cmd == "type":
        res = hands.type_text(args.text)
    elif args.cmd == "hotkey":
        res = hands.press_hotkey(args.keys)
    else:
        res = hands.focus_window(args.text)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
