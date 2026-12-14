#!/usr/bin/env -S uv run -s
# /// script
# requires-python = ">=3.10"
# ///
# this_file: build.py
"""
Build Sunatra deliverables with uv + hatch + PyInstaller.

Deliverables land in ``dist/``:
  1. Python distribution — ``sunatra-X.Y.Z-py3-none-any.whl`` + sdist (``uv build``),
     for PyPI / ``uv tool install``. The version is stamped from the git tag by
     hatch-vcs.
  2. Standalone app — one-file ``Sunatra`` / ``Sunatra.exe`` on Windows/Linux and a
     ``Sunatra.app`` bundle on macOS (PyInstaller), for end users without Python.
  3. Chrome extension — reproducible ``Sunatra-chrome.zip`` for Load unpacked.

Run directly (uv resolves its own environment):
    ./build.py              # clean + wheel/sdist + standalone executable + Chrome ZIP
    ./build.py --wheel      # clean + wheel/sdist only (fast; used by publish/install)
    ./build.py --exe        # clean + standalone executable only
    ./build.py --chrome     # build the Chrome ZIP alongside existing artifacts

Importable too: ``from build import build_wheel, build_executable, clean``.
"""

import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
APP_NAME = "Sunatra"
ENTRY = ROOT / "sunatra" / "__main__.py"


def _run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def clean() -> None:
    """Remove previous build artifacts via hatch."""
    _run(["uvx", "hatch", "clean"])


def build_wheel() -> None:
    """Build the wheel + sdist into dist/ (version stamped from the git tag)."""
    _run(["uv", "build"])


def _icon() -> str | None:
    if sys.platform == "win32":
        cand = ROOT / "sunatra" / "resources" / "icon.ico"
    elif sys.platform == "darwin":
        cand = ROOT / "sunatra" / "resources" / "icon.icns"
    else:
        return None
    return str(cand) if cand.exists() else None


def build_executable() -> None:
    """Build the standalone app via PyInstaller, inside the project env (uv run)."""
    args = [
        "uv",
        "run",
        "--extra",
        "dev",
        "pyinstaller",
        str(ENTRY),
        "--name",
        APP_NAME,
        "--noconfirm",
        "--clean",
        "--windowed",
        "--paths",
        str(ROOT),  # so `import sunatra` resolves
    ]
    # One-file everywhere except macOS, where a .app bundle (onedir) is standard.
    if sys.platform != "darwin":
        args.append("--onefile")
    icon = _icon()
    if icon:
        args += ["--icon", icon]
    _run(args)


def build_chrome() -> None:
    """Package the unpacked extension with stable member order and timestamps."""
    extension = ROOT / "chrome_extension"
    if not (extension / "manifest.json").is_file():
        raise FileNotFoundError(extension / "manifest.json")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    runtime_files = [*extension.glob("*"), *extension.glob("icons/*.png"), *extension.glob("vendor/*")]
    licenses = {"chrome_extension/LICENSE": ROOT / "LICENSE"}
    with ZipFile(dist / "Sunatra-chrome.zip", "w") as archive:
        for name, path in licenses.items():
            member = ZipInfo(name)
            member.create_system = 3
            archive.writestr(member, path.read_bytes())
        for path in sorted(runtime_files):
            if path.suffix in {".js", ".mjs", ".json", ".html", ".css", ".png", ".txt"} and path.is_file():
                member = ZipInfo(path.relative_to(ROOT).as_posix())
                member.create_system = 3
                archive.writestr(member, path.read_bytes())


def build_all() -> None:
    clean()
    build_wheel()
    build_executable()
    build_chrome()


def main() -> None:
    if "--wheel" in sys.argv:
        clean()
        build_wheel()
    elif "--exe" in sys.argv:
        clean()
        build_executable()
    elif "--chrome" in sys.argv:
        build_chrome()
    else:
        build_all()
    print(f"\nBuild complete. Artifacts in: {ROOT / 'dist'}")


if __name__ == "__main__":
    main()
