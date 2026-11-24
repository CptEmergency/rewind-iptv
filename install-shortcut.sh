#!/usr/bin/env bash
set -euo pipefail
rewind_app_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
if [[ ! -f "$rewind_app_dir/launch.sh" ]]; then
    echo 'Place install-shortcut.sh in your rewind-iptv folder, beside launch.sh, then run it again.' >&2
    exit 1
fi
python3 - "$rewind_app_dir" "$@" <<'PY'
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description="Create Rewind IPTV shortcuts")
parser.add_argument("root", type=Path)
parser.add_argument("--desktop", action="store_true", help="Also create a shortcut on the Desktop")
parser.add_argument("--desktop-dir", type=Path, help="Override the Desktop directory")
args = parser.parse_args()
root = args.root

def desktop_string(value):
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")

def exec_argument(value):
    # Desktop Entry Exec quoting is independent of shell quoting. Its general
    # string escaping runs before its quoted-argument escaping; preserve both.
    value = value.replace("%", "%%")
    for character in ("\\", '"', "`", "$"):
        value = value.replace(character, "\\" + character)
    return desktop_string('"' + value + '"')

launcher = root / "launch.sh"
launcher.chmod(launcher.stat().st_mode | 0o100)
icon = next((path for path in (root / "assets/rewind.svg", root / "current/assets/rewind.svg") if path.is_file()), None)
content = "\n".join([
    "[Desktop Entry]", "Type=Application", "Version=1.0", "Name=Rewind IPTV",
    "Comment=Watch live television and replay programmes from your provider archive",
    "Exec=/bin/bash " + exec_argument(str(launcher)), "Path=" + desktop_string(str(root)),
    "Icon=" + desktop_string(str(icon)) if icon else "Icon=video-display",
    "Terminal=false", "Categories=AudioVideo;Video;Player;",
    "StartupNotify=true", "StartupWMClass=rewind-iptv", "",
])
folder_shortcut = root / "Start Rewind.desktop"
data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share").expanduser()
if not data_home.is_absolute():
    raise SystemExit("XDG_DATA_HOME must be an absolute path. Unset it and run this installer again.")
menu_shortcut = data_home / "applications/rewind-iptv.desktop"
menu_shortcut.parent.mkdir(parents=True, exist_ok=True)
paths = [folder_shortcut, menu_shortcut]
if args.desktop or args.desktop_dir:
    desktop = args.desktop_dir
    if desktop is None and shutil.which("xdg-user-dir"):
        result = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, check=False)
        candidate = Path(result.stdout.strip())
        if result.returncode == 0 and candidate.is_absolute() and candidate != Path.home():
            desktop = candidate
    desktop = (desktop or Path.home() / "Desktop").expanduser().resolve()
    desktop.mkdir(parents=True, exist_ok=True)
    paths.append(desktop / "Rewind IPTV.desktop")
for path in paths:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    print("Created:", path)

# Desktop trust metadata is supported by some file managers. Others ask the
# user to choose Allow Launching, or allow launching only from the app menu.
if shutil.which("gio"):
    for path in paths:
        if path != menu_shortcut:
            subprocess.run(["gio", "set", str(path), "metadata::trusted", "true"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
if shutil.which("update-desktop-database"):
    subprocess.run(["update-desktop-database", str(menu_shortcut.parent)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
print("\nOpen Start Rewind.desktop, or search for Rewind IPTV in your Applications menu.")
print("If asked, right-click the shortcut and choose Allow Launching.")
print("If your file manager opens it as text, use the Applications menu instead.")
print("If you move the app folder, run this installer again to update the paths.")
PY
