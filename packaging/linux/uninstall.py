#!/usr/bin/env python3
"""Remove a user-installed Rewind app while keeping its separate data."""

import errno
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def uninstall(prefix):
    marker = prefix / ".rewind-install"
    if not marker.is_file() or marker.is_symlink() or marker.read_text() != str(prefix):
        raise ValueError("This folder does not contain a managed Rewind IPTV installation.")

    record_file = prefix / ".rewind-shortcuts.json"
    records = json.loads(record_file.read_text()) if record_file.is_file() else {}
    for name in ("releases", ".venv"):
        directory = prefix / name
        if directory.is_symlink():
            directory.unlink()
        elif directory.is_dir():
            shutil.rmtree(directory)
    for name, checksum in records.items():
        shortcut = Path(name)
        if (not shortcut.is_symlink() and shortcut.is_file()
                and hashlib.sha256(shortcut.read_bytes()).hexdigest() == checksum):
            shortcut.unlink()
    for name in ("current", "launch.sh", "install-shortcut.sh", ".rewind-shortcuts.json", ".rewind-install", "Uninstall Rewind"):
        (prefix / name).unlink(missing_ok=True)
    try:
        prefix.rmdir()
    except OSError as error:
        if error.errno != errno.ENOTEMPTY:
            raise


def main():
    prefix = Path(__file__).resolve().parent
    message = f"Remove Rewind IPTV from {prefix}?\n\nClose the app before continuing. Your saved login and watch history will be kept."
    graphical = shutil.which("zenity") and not sys.stdin.isatty()
    if graphical:
        result = subprocess.run(["zenity", "--question", "--no-markup", "--title=Uninstall Rewind IPTV",
                                 f"--text={message}"], check=False)
        approved = result.returncode == 0
    elif sys.stdin.isatty():
        approved = input(f"{message}\nUninstall [y/N]? ").strip().lower() == "y"
    else:
        print("Open Uninstall Rewind IPTV from a terminal if Zenity is unavailable.", file=sys.stderr)
        return 1
    if not approved:
        return 0
    try:
        uninstall(prefix)
    except (OSError, ValueError) as error:
        message = f"Uninstall did not finish. {error}"
        if graphical:
            subprocess.run(["zenity", "--error", "--no-markup", "--title=Uninstall Rewind IPTV",
                            f"--text={message}"], check=False)
        print(message, file=sys.stderr)
        return 1
    if graphical:
        subprocess.run(["zenity", "--info", "--no-markup", "--title=Uninstall Rewind IPTV",
                        "--text=Rewind IPTV was removed. Your saved login and watch history were kept."], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
