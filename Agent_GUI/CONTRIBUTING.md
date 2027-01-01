# Contributing to Agent_GUI

Thank you for contributing to **Agent_GUI**!

## Development Setup

Clone the `KanakSaini04/Agent_GUI` repository and install dependencies inside a local virtual environment:

```powershell
cd Agent_GUI
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Architecture Conventions

- **Zero unnecessary dependencies** — Prefer Python stdlib, built-in Windows 11 APIs, and already-installed packages before adding anything to `requirements.txt`.
- **Safety first** — Every new mutating action must call `safety.check_allowed(action, params)` and log execution outcomes via `safety.log_action(...)`.
- **Parity across all 3 bridges** — When adding a new capability, wire it into:
  1. `agent_gui/bridge.py` (`SUPPORTED_ACTIONS` + `dispatch`)
  2. `agent_gui/server.py` (FastAPI route)
  3. `agent_gui/mcp_server.py` (`@mcp.tool()`)
- **Documentation** — Update `docs/API_REFERENCE.md` and `CHANGELOG.md` alongside code changes.

## Verification Checklist

Before committing or opening a pull request:

```powershell
.\.venv\Scripts\python.exe -m py_compile agent_gui/*.py run_server.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- All unit tests pass without needing a live desktop or external network.
- No secrets, temporary screenshots (`work/captures/`), or action logs (`logs/actions.jsonl`) are staged in git.
