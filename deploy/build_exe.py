r"""Build a standalone executable of the simulator (no Python needed to run it).

    .venv\Scripts\pip install -r requirements-build.txt     (Linux: .venv/bin/pip)
    .venv\Scripts\python deploy\build_exe.py

Result: dist/m-tec-simulator/ with the executable (m-tec-simulator.exe on
Windows) and config.yaml next to it. Copy the whole folder to the other PC.
PyInstaller builds for the OS it runs on: build on Windows for Windows, on
Linux for Linux.
"""

import os
import shutil
import sys
from pathlib import Path

import nicegui
import PyInstaller.__main__

NAME = "m-tec-simulator"
ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DIST = ROOT / "dist" / NAME


def main() -> None:
    nicegui_dir = Path(nicegui.__file__).parent
    PyInstaller.__main__.run(
        [
            str(ROOT / "deploy" / "simulator_exe.py"),
            "--name", NAME,
            "--onefile",  # one executable file
            "--console",  # keep the console: log output, stop with Ctrl+C
            "--paths", str(ROOT),  # find the simulator package
            # NiceGUI's static files (JS/CSS) are not found by import analysis
            "--add-data", f"{nicegui_dir}{os.pathsep}nicegui",
            "--distpath", str(DIST),
            "--workpath", str(BUILD),
            "--specpath", str(BUILD),
            "--noconfirm",
            "--clean",
        ]
    )
    shutil.copy2(ROOT / "config.yaml", DIST / "config.yaml")
    exe = DIST / (NAME + (".exe" if sys.platform == "win32" else ""))
    print(f"\nBuilt {exe}\nCopy the folder {DIST} to the target PC (keep config.yaml next to the executable).")


if __name__ == "__main__":
    main()
