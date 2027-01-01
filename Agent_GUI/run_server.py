"""Launch Agent_GUI local FastAPI server."""

from __future__ import annotations

import uvicorn

from agent_gui.config import enable_dpi_awareness, load_config
from agent_gui.local_brain import ensure_ollama_running


def main() -> None:
    enable_dpi_awareness()
    cfg = load_config()
    o_cfg = cfg.get("ollama", {})
    if o_cfg.get("auto_start", True):
        o_host = str(o_cfg.get("host", "127.0.0.1"))
        o_port = int(o_cfg.get("port", 11434))
        res = ensure_ollama_running(host=o_host, port=o_port)
        if res.get("already_running"):
            print(f"[Agent_GUI] Ollama already running on {o_host}:{o_port}")
        elif res.get("started") and res.get("ok"):
            print(f"[Agent_GUI] Auto-started Ollama (PID {res.get('pid')}) on {o_host}:{o_port}")
        else:
            print(f"[Agent_GUI] Ollama auto-start skipped: {res.get('error', 'unavailable')}")

    host = str(cfg.get("host", "127.0.0.1"))
    port = int(cfg.get("port", 8765))
    uvicorn.run("agent_gui.server:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
