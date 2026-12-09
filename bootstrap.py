#!/usr/bin/env python3
"""Portable Image2Scene setup and local demo. Defaults to read-only diagnostics.

python bootstrap.py --check
python bootstrap.py --install --browser chromium
python bootstrap.py --demo --serve

No API key, original Windows path, paid model, font, or TTS is required by the
Training Lodge demo. Installing packages/browser requires an internet connection.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import webbrowser

ROOT = Path(__file__).resolve().parent
BROWSERS = ("chromium", "chrome", "msedge", "none")
REQUIRED = ("numpy", "scipy", "opencv-python", "Pillow", "av", "playwright")


def venv_python(root: Path, os_name: str | None = None) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if (os_name or os.name) == "nt" else "bin/python")


def install_plan(root: Path, interpreter: str, browser: str = "chromium",
                 os_name: str | None = None) -> list[list[str]]:
    if browser not in BROWSERS:
        raise ValueError("Unsupported browser: " + browser)
    py = str(venv_python(root, os_name))
    commands = [[interpreter, "-m", "venv", str(root / ".venv")],
                [py, "-m", "pip", "install", "-r", str(root / "requirements.txt")]]
    if browser == "chromium":
        commands.append([py, "-m", "playwright", "install", "chromium"])
    return commands


def execute_plan(commands: list[list[str]], root: Path, dry_run: bool = False) -> None:
    for command in commands:
        print(json.dumps({"command": command, "cwd": str(root), "dry_run": dry_run}), flush=True)
        if not dry_run:
            subprocess.run(command, cwd=root, check=True, shell=False)


def diagnose(root: Path) -> dict:
    packages = {}
    for name in REQUIRED:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    fixture = root / "movie2scene/examples/training_lodge.object-plan.json"
    return {
        "schema": "image2scene.environment/1", "platform": platform.platform(),
        "python": platform.python_version(), "interpreter": sys.executable,
        "python_supported": sys.version_info >= (3, 10),
        "root": str(root), "venv_interpreter": str(venv_python(root)),
        "venv_exists": venv_python(root).is_file(), "packages": packages,
        "ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe"),
        "node": shutil.which("node"), "blender": shutil.which("blender"),
        "fixture_available": fixture.is_file(),
        "cpu_ready": sys.version_info >= (3, 10) and all(packages.values()) and fixture.is_file(),
        "gpu_verified": False, "human_approval": False,
        "notes": ["Diagnostics concern this interpreter; activate .venv or use its python for an installed check.",
                  "FFmpeg is optional for scene construction, required for video/master workflows.",
                  "GPU/visual quality must be checked from actual frames on this machine.",
                  "Character models, reference media, AI credentials and native Oriverse are separate dependencies."]
    }


def valid_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def demo_plan(root: Path, interpreter: Path, out: Path) -> list[str]:
    return [str(interpreter), "-B", "-m", "movie2scene.weave_facade", "--object-plan",
            str(root / "movie2scene/examples/training_lodge.object-plan.json"), "--out-dir", str(out)]


def serve_demo(directory: Path, port: int, open_browser: bool = True) -> None:
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    # Loopback only. Do not expose the checkout, source images or credentials.
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/facade.html"
        print("Preview: " + url, flush=True)
        print("Stop with Ctrl+C. This is a local preview, not publication approval.", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Read-only environment report (the default)")
    parser.add_argument("--install", action="store_true", help="Create/update .venv and install declared dependencies")
    parser.add_argument("--browser", choices=BROWSERS, default="chromium")
    parser.add_argument("--dry-run", action="store_true", help="Print setup/build commands without executing them")
    parser.add_argument("--demo", action="store_true", help="Build the offline procedural Training Lodge example")
    parser.add_argument("--serve", action="store_true", help="Serve the newly built demo on loopback; requires --demo")
    parser.add_argument("--no-open", action="store_true", help="Do not launch the user's browser")
    parser.add_argument("--port", type=valid_port, default=8765)
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        parser.error("Python 3.10+ is required; Python 3.12 is the reference environment")
    if args.serve and not args.demo:
        parser.error("--serve requires --demo; existing projects are never selected implicitly")
    try:
        if args.install:
            if not (ROOT / "requirements.txt").is_file():
                raise FileNotFoundError("requirements.txt is missing from this checkout")
            execute_plan(install_plan(ROOT, sys.executable, args.browser), ROOT, args.dry_run)
        if args.demo:
            interpreter = venv_python(ROOT)
            if not interpreter.is_file() and not args.dry_run:
                interpreter = Path(sys.executable)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            out = ROOT / "workspace/quickstart" / ("training-lodge-" + stamp)
            execute_plan([demo_plan(ROOT, interpreter, out)], ROOT, args.dry_run)
            if not args.dry_run:
                html = out / "facade.html"
                if not html.is_file():
                    raise RuntimeError("Build returned without facade.html; inspect the builder output")
                print("Built: " + str(html), flush=True)
                if args.serve:
                    serve_demo(out, args.port, not args.no_open)
        if args.check or not (args.install or args.demo):
            report = diagnose(ROOT)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report["cpu_ready"] else 2
        return 0
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print("Image2Scene setup failed: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
