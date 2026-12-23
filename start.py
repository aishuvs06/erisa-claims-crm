"""Set up and run the app with one command: python start.py

Installs what is missing, builds the frontend, creates the database, loads the sample data
the first time, and serves everything at http://localhost:8000. Safe to run again.
Needs Python 3.11+ and Node 22+. Works on Windows, macOS and Linux.
"""

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
VENV = BACKEND / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(*command: str, cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def main() -> None:
    if sys.version_info < (3, 11):
        sys.exit("This app needs Python 3.11 or newer.")
    npm = shutil.which("npm")
    if not npm:
        sys.exit("This app needs Node.js 22 or newer: https://nodejs.org")

    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
    if not PYTHON.exists():
        print("Setting up Python...")
        venv.create(VENV, with_pip=True)
    run(str(PYTHON), "-m", "pip", "install", "-q", "-e", ".[dev]", cwd=BACKEND)
    print("Building the frontend...")
    run(npm, "ci", "--no-fund", "--no-audit", cwd=FRONTEND)
    run(npm, "run", "build", cwd=FRONTEND)

    run(str(PYTHON), "-m", "app.cli", "migrate", cwd=BACKEND)
    run(str(PYTHON), "-m", "app.cli", "demo", cwd=BACKEND)
    print("Open http://localhost:8000   (Ctrl+C to stop)\n")
    try:
        run(str(PYTHON), "-m", "uvicorn", "app.main:app", "--port", "8000", cwd=BACKEND)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
