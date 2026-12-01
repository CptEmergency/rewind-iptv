"""Prepare a pinned runtime and start the player, including from a desktop entry."""

from __future__ import annotations

from contextlib import contextmanager
import os
import shutil
import subprocess
import sys
from pathlib import Path


def pinned_versions(requirements: Path) -> dict[str, str]:
    pins = {}
    for line in requirements.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, version = line.split("==", 1)
            pins[name.strip()] = version.strip()
    return pins


def runtime_matches(python: Path, requirements: Path) -> bool:
    if not python.is_file():
        return False
    pins = pinned_versions(requirements)
    code = ("import importlib.metadata as m, sys; "
            f"pins={pins!r}; "
            "from PySide6 import QtWidgets, QtMultimedia; "
            "sys.exit(0 if all(m.version(name)==version for name,version in pins.items()) else 1)")
    result = subprocess.run([str(python), "-c", code], capture_output=True, timeout=30)
    return result.returncode == 0


def prepare_runtime(directory: Path, requirements: Path) -> Path:
    python = directory / "bin/python"
    if runtime_matches(python, requirements):
        return python
    with runtime_setup_notice():
        print("Preparing Rewind IPTV's pinned Python packages…", flush=True)
        if not python.exists():
            subprocess.run([sys.executable, "-m", "venv", str(directory)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                        "-r", str(requirements)], check=True)
        if not runtime_matches(python, requirements):
            raise RuntimeError("The installed Qt packages could not be loaded. Check the Linux runtime dependencies in README.md.")
    return python


@contextmanager
def runtime_setup_notice():
    progress = None
    if os.environ.get("REWIND_SETUP_DIALOG") == "1" and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        if tool := shutil.which("zenity"):
            try:
                progress = subprocess.Popen(
                    [tool, "--progress", "--pulsate", "--no-cancel", "--title=Rewind IPTV", "--width=420",
                     "--text=Setting up playback libraries. Rewind will open when the download is complete."],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except OSError:
                pass
    try:
        yield
    finally:
        if progress is not None:
            progress.stdin.close()
            if progress.poll() is None:
                progress.terminate()
            try:
                progress.wait(timeout=2)
            except subprocess.TimeoutExpired:
                progress.kill()
                progress.wait()


def show_startup_error(message):
    print(message, file=sys.stderr)
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return
    try:
        if tool := shutil.which("zenity"):
            subprocess.run([tool, "--error", "--title=Rewind IPTV", "--width=480", "--no-markup", "--text=" + message], check=False)
        elif tool := shutil.which("kdialog"):
            subprocess.run([tool, "--title", "Rewind IPTV", "--error", message], check=False)
    except OSError:
        pass


def main():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    # Help and version checks work without installing Qt or opening a window.
    if any(argument in {"--help", "-h", "--version", "--diagnostics"} for argument in sys.argv[1:]):
        os.execv(sys.executable, [sys.executable, "-m", "rewind", *sys.argv[1:]])
    if sys.version_info < (3, 10):
        show_startup_error("Rewind IPTV requires Python 3.10 or newer.")
        return 2
    try:
        directory = Path(os.environ.get("REWIND_RUNTIME", root / ".venv"))
        python = prepare_runtime(directory, root / "requirements.txt")
        check = subprocess.run([str(python), "-c",
                                "from rewind.startup import check_display; import sys; "
                                "problem=check_display(); print(problem or ''); sys.exit(2 if problem else 0)"],
                               capture_output=True, text=True, timeout=15)
        if check.returncode:
            show_startup_error(check.stdout.strip() or "The graphical runtime could not start. Run launch.sh in a terminal to check the installation.")
            return 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        show_startup_error("Rewind IPTV could not prepare its Python runtime. Run launch.sh in a terminal to see the setup output. Check Python, python3-venv and your internet connection.")
        return 2
    command = [str(python), "-m", "rewind", *sys.argv[1:]]
    if sys.platform.startswith("linux"):
        from .diagnostics import data_path, supervise
        return supervise(command, data_path(sys.argv[1:]))
    os.execv(str(python), command)


if __name__ == "__main__":
    raise SystemExit(main())
