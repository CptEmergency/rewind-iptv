"""Per-user Windows install with release directories and an atomic pointer."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .settings import data_directory


def default_prefix():
    if sys.platform == "win32":
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\RewindIPTV"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as registration:
                registered, _ = winreg.QueryValueEx(registration, "InstallLocation")
                if isinstance(registered, str) and Path(registered).is_absolute():
                    return Path(registered)
        except OSError:
            pass
    configured = os.environ.get("LOCALAPPDATA", "")
    base = Path(configured) if configured and Path(configured).is_absolute() else Path.home() / "AppData/Local"
    return base / "Programs/RewindIPTV"


def atomic_bytes(path, content):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".rewind-", delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def create_shortcuts(prefix, release):
    environment = dict(os.environ, REWIND_INSTALL_PREFIX=str(prefix), REWIND_INSTALL_RELEASE=str(release))
    powershell = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(release / "windows-shortcuts.ps1")], env=environment, check=True)


def validate_install_folder(prefix):
    data = data_directory().resolve()
    if prefix.is_relative_to(data) or data.is_relative_to(prefix) or prefix == Path(prefix.anchor):
        raise ValueError("Choose a dedicated folder outside Rewind's saved data folder.")
    if not prefix.exists() or (prefix.is_dir() and not any(prefix.iterdir())):
        return
    pointer = prefix / "current.txt"
    releases = prefix / "releases"
    if pointer.is_file() and releases.resolve() == releases:
        name = pointer.read_text(encoding="ascii", errors="replace").strip()
        if re.fullmatch(r"\d+\.\d+\.\d+-[a-zA-Z0-9_]+", name):
            release = releases / name
            if (release / "bundle-manifest.json").is_file() and (release / "runtime/python.exe").is_file():
                return
    raise ValueError("Choose an empty folder or your existing Rewind IPTV installation folder.")


def install(root: Path, prefix: Path | None = None):
    root, prefix = root.resolve(), (prefix or default_prefix()).resolve()
    if prefix == root or prefix.is_relative_to(root):
        raise ValueError("Install outside the extracted source folder.")
    if not (root / "runtime/python.exe").is_file():
        raise ValueError("The complete bundled Windows runtime is required.")
    validate_install_folder(prefix)
    releases = prefix / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    release = Path(tempfile.mkdtemp(prefix=__version__ + "-", dir=releases))
    pointer = prefix / "current.txt"
    previous = pointer.read_bytes() if pointer.exists() else None
    activated = False
    try:
        print("Copying Rewind IPTV and its bundled runtime...", flush=True)
        for name in ("rewind", "assets", "runtime"):
            shutil.copytree(root / name, release / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ("windows-bootstrap.py", "windows-shortcuts.ps1", "README-WINDOWS.txt", "LICENSE", "requirements.txt", "requirements-windows.txt", "windows-runtime-lock.json", "bundle-manifest.json"):
            shutil.copyfile(root / name, release / name)
        # Check DLL imports before changing what the existing shortcuts launch.
        subprocess.run([str(release / "runtime/python.exe"), "-I", "-c",
                        "from PySide6 import QtWidgets, QtMultimedia, QtSvg; import sqlite3, ssl; "
                        "from zoneinfo import ZoneInfo; ZoneInfo('Europe/London')"], check=True)
        for name in ("Start Rewind.cmd", "Start Rewind.vbs"):
            atomic_bytes(prefix / name, (root / name).read_bytes())
        atomic_bytes(pointer, (release.name + "\n").encode("ascii"))
        activated = True
        create_shortcuts(prefix, release)
        print(f"Rewind IPTV {__version__} installed at {prefix}")
        print("Your saved source and programme guide are kept in their existing data folder.")
        return release
    except Exception:
        if activated:
            if previous is None:
                pointer.unlink(missing_ok=True)
            else:
                atomic_bytes(pointer, previous)
        shutil.rmtree(release, ignore_errors=True)
        if previous is None:
            for name in ("Start Rewind.cmd", "Start Rewind.vbs"):
                (prefix / name).unlink(missing_ok=True)
            if not any(releases.iterdir()):
                releases.rmdir()
        raise
