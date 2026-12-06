#!/usr/bin/env python3
"""Build a standalone ASHCRYPT executable with PyInstaller.

    pip install pyinstaller
    python build.py            # -> dist/ashcrypt-<os>[.exe]
    python build.py --clean    # remove build/ dist/ *.spec first

The game itself needs only the Python standard library; PyInstaller is only
needed to produce the single-file executable for people who don't have Python.
"""
import argparse
import os
import platform
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(ROOT, "ashcrypt.py")


def read_version() -> str:
    with open(SOURCE, encoding="utf-8") as f:
        m = re.search(r'GAME_VERSION\s*=\s*"([^"]+)"', f.read())
    return m.group(1) if m else "0.0.0"


def os_tag() -> str:
    return {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(platform.system(), platform.system().lower())


def main() -> int:
    parser = argparse.ArgumentParser(description="Build ASHCRYPT into a single executable.")
    parser.add_argument("--clean", action="store_true", help="remove build/, dist/ and .spec files first")
    args = parser.parse_args()

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is not installed. Run:  pip install pyinstaller", file=sys.stderr)
        return 1

    if args.clean:
        for folder in ("build", "dist"):
            shutil.rmtree(os.path.join(ROOT, folder), ignore_errors=True)
        for name in os.listdir(ROOT):
            if name.endswith(".spec"):
                os.remove(os.path.join(ROOT, name))

    version = read_version()
    out_name = f"ashcrypt-{os_tag()}"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--console",  # the game runs in the terminal
        "--name", out_name,
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
        SOURCE,
    ]
    print(f"Building ASHCRYPT v{version} for {os_tag()} ...")
    print(" ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print("Build failed.", file=sys.stderr)
        return result.returncode

    exe = out_name + (".exe" if platform.system() == "Windows" else "")
    path = os.path.join(ROOT, "dist", exe)
    if not os.path.exists(path):
        print(f"Expected output not found: {path}", file=sys.stderr)
        return 1
    print(f"\nDone: {path} ({os.path.getsize(path) / 1_000_000:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
