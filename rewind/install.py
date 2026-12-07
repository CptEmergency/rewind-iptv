"""Per-user installation with an atomic switch between code releases."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import __version__
from .launcher import prepare_runtime
from .settings import data_directory


STABLE_LAUNCHER = '''#!/usr/bin/env bash
set -euo pipefail
rewind_install_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
export REWIND_RUNTIME="$rewind_install_dir/.venv"
cd -- "$rewind_install_dir/current"
exec /bin/bash ./launch.sh "$@"
'''


def release_files(root):
    files = [root / name for name in ("launch.sh", "install.sh", "install-shortcut.sh", "requirements.txt", "README.md", "LICENSE")]
    files += sorted((root / "rewind").glob("*.py"))
    files += sorted((root / "assets").glob("*.svg"))
    files += sorted((root / "assets").glob("*.mp4"))
    files.append(root / "packaging/linux/uninstall.py")
    return files


def atomic_text(path: Path, content: str, mode=0o755):
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(content)
    temporary.chmod(mode)
    os.replace(temporary, path)


def older_install(prefix):
    current = prefix / "current"
    release = current.resolve()
    return (current.is_symlink() and release.parent == prefix / "releases"
            and (release / "manifest.json").is_file() and (prefix / "launch.sh").is_file())


def install(root: Path, prefix: Path, desktop_dir: Path | None = None, desktop=True):
    root, prefix = root.resolve(), prefix.expanduser().resolve()
    # A source checkout must stay removable after a permanent installation.
    if prefix == root or prefix.is_relative_to(root):
        raise ValueError("Choose an install location outside the extracted app folder.")
    data = data_directory().resolve()
    if prefix.is_relative_to(data) or data.is_relative_to(prefix) or prefix == Path(prefix.anchor):
        raise ValueError("Choose a dedicated folder outside Rewind's saved data folder.")
    marker = prefix / ".rewind-install"
    managed = marker.is_file() and not marker.is_symlink() and marker.read_text() == str(prefix)
    if not managed and prefix.exists() and (not prefix.is_dir() or any(prefix.iterdir())) and not older_install(prefix):
        raise ValueError("Choose an empty folder or your existing Rewind IPTV installation folder.")
    current = prefix / "current"
    if current.exists() and not current.is_symlink():
        raise ValueError("The installation's current path is not a release symlink. Choose another install location.")
    releases = prefix / "releases"
    if releases.is_symlink() or (prefix / ".venv").is_symlink():
        raise ValueError("Choose a folder with its own app and runtime directories.")
    releases.mkdir(parents=True, exist_ok=True)
    atomic_text(marker, str(prefix), 0o644)
    release = Path(tempfile.mkdtemp(prefix=__version__ + "-", dir=releases))
    previous_release = os.readlink(current) if current.is_symlink() else None
    activated = False
    try:
        hashes = {}
        for source in release_files(root):
            relative = source.relative_to(root)
            target = release / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(0o755 if target.suffix == ".sh" else 0o644)
            hashes[str(relative)] = hashlib.sha256(target.read_bytes()).hexdigest()
        (release / "manifest.json").write_text(json.dumps({"version": __version__, "sha256": hashes}, indent=2))
        print("Preparing installed runtime. Saved source settings and guide data are kept in their existing data directory.", flush=True)
        python = prepare_runtime(prefix / ".venv", release / "requirements.txt")
        subprocess.run([str(python), "-m", "compileall", "-q", "rewind"], cwd=release, check=True)
        # Verify native dependencies before changing the active code release.
        subprocess.run([str(python), "-c", "from rewind.startup import check_display; "
                        "problem=check_display(); print(problem or 'Runtime ready'); "
                        "raise SystemExit(2 if problem else 0)"], cwd=release, check=True)
        if not (prefix / "launch.sh").exists():
            atomic_text(prefix / "launch.sh", STABLE_LAUNCHER)
        next_link = prefix / "current.new"
        next_link.unlink(missing_ok=True)
        next_link.symlink_to(release.relative_to(prefix))
        os.replace(next_link, current)
        activated = True
        atomic_text(prefix / "launch.sh", STABLE_LAUNCHER)
        atomic_text(prefix / "install-shortcut.sh", (release / "install-shortcut.sh").read_text())
        atomic_text(prefix / "Uninstall Rewind", (release / "packaging/linux/uninstall.py").read_text())
        arguments = ["bash", str(prefix / "install-shortcut.sh"), "--managed"]
        if desktop:
            arguments.append("--desktop")
        if desktop_dir:
            arguments += ["--desktop-dir", str(desktop_dir.expanduser().resolve())]
        subprocess.run(arguments, check=True)
        print(f"\nRewind IPTV {__version__} installed at {prefix}")
        print("Start it from the Rewind IPTV Desktop shortcut or your Applications menu.")
        return release
    except Exception:
        if activated:
            if previous_release is not None:
                restore = prefix / "current.restore"
                restore.unlink(missing_ok=True)
                restore.symlink_to(previous_release)
                os.replace(restore, current)
            else:
                current.unlink(missing_ok=True)
            activated = False
        raise
    finally:
        if not activated:
            shutil.rmtree(release, ignore_errors=True)


def zenity(*arguments):
    return subprocess.run(["zenity", *arguments], capture_output=True, text=True, check=False)


def choose_folder(default):
    selection = zenity("--list", "--title=Rewind IPTV Setup", "--text=Choose where to install Rewind IPTV.",
                       "--hide-header", "--column=Location", f"Use {default}", "Browse for a folder…")
    if selection.returncode:
        return None
    if selection.stdout.strip() != "Browse for a folder…":
        return default
    selection = zenity("--file-selection", "--directory", "--title=Choose a folder for Rewind IPTV",
                       f"--filename={Path.home()}/")
    if selection.returncode:
        return None
    chosen = Path(selection.stdout.rstrip("\n")).resolve()
    return chosen if (chosen / ".rewind-install").is_file() or older_install(chosen) else chosen / "rewind-iptv"


def main():
    parser = argparse.ArgumentParser(description="Install Rewind IPTV and its shortcuts for the current user")
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local/opt/rewind-iptv")
    parser.add_argument("--desktop-dir", type=Path, help="Override the Desktop shortcut directory")
    parser.add_argument("--no-desktop", action="store_true", help="Create only the folder and Applications-menu shortcuts")
    parser.add_argument("--gui", action="store_true", help="Choose a folder in the graphical installer")
    args = parser.parse_args()
    prefix = args.prefix
    if args.gui:
        if not shutil.which("zenity"):
            print("Graphical setup needs Zenity. Run the installer in a terminal with --prefix to choose a folder.")
            return 1
        prefix = choose_folder(prefix)
        if prefix is None or zenity("--question", "--no-markup", "--title=Rewind IPTV Setup",
                                    f"--text=Install Rewind IPTV in {prefix}?\n\nClose Rewind before updating.").returncode:
            return 0
        os.environ["REWIND_SETUP_DIALOG"] = "1"
    try:
        install(Path(__file__).resolve().parents[1], prefix, args.desktop_dir, not args.no_desktop)
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
        message = f"Installation did not complete. {error}"
        print(message)
        if args.gui:
            zenity("--error", "--no-markup", "--title=Rewind IPTV Setup", f"--text={message}")
        return 1
    if args.gui:
        zenity("--info", "--no-markup", "--title=Rewind IPTV Setup",
               "--text=Rewind IPTV is installed. Open Rewind IPTV from Applications.\n"
               "Use Uninstall Rewind IPTV from the same menu to remove it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
