"""Optional PyInstaller packager for Agent_GUI standalone Windows .exe build.

Usage:
    .\.venv\Scripts\python.exe -m pip install pyinstaller
    .\.venv\Scripts\python.exe build_exe.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "run_server.py"
    if not entry.is_file():
        print(f"Entry point not found: {entry}")
        return 1

    pyinstaller = shutil.which("pyinstaller")
    if not pyinstaller:
        print("PyInstaller is not installed in the current environment.")
        print("Install it first with:")
        print(f"  {sys.executable} -m pip install pyinstaller")
        print("Then re-run:")
        print(f"  {sys.executable} build_exe.py")
        return 2

    cmd = [
        pyinstaller,
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "Agent_GUI",
        "--add-data",
        f"{root / 'config.json'};.",
        str(entry),
    ]
    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(root))
    if proc.returncode == 0:
        print(f"Build complete: {root / 'dist' / 'Agent_GUI.exe'}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
