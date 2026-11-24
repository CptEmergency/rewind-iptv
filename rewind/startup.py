"""Check native Qt dependencies before QApplication can abort the process."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


DEBIAN_PACKAGES = {
    "libxcb-cursor.so.0": "libxcb-cursor0",
    "libxcb-icccm.so.4": "libxcb-icccm4",
    "libxcb-image.so.0": "libxcb-image0",
    "libxcb-keysyms.so.1": "libxcb-keysyms1",
    "libxcb-render-util.so.0": "libxcb-render-util0",
    "libxcb-xinerama.so.0": "libxcb-xinerama0",
    "libxcb-randr.so.0": "libxcb-randr0",
    "libxcb-shape.so.0": "libxcb-shape0",
    "libxcb-xfixes.so.0": "libxcb-xfixes0",
    "libxcb-sync.so.1": "libxcb-sync1",
    "libxcb-xkb.so.1": "libxcb-xkb1",
    "libxkbcommon-x11.so.0": "libxkbcommon-x11-0",
    "libxkbcommon.so.0": "libxkbcommon0",
    "libX11-xcb.so.1": "libx11-xcb1",
    "libGL.so.1": "libgl1",
    "libEGL.so.1": "libegl1",
    "libdbus-1.so.3": "libdbus-1-3",
}


def uses_xcb(environment) -> bool:
    platform = environment.get("QT_QPA_PLATFORM", "").split(";")[0].split(":")[0]
    if platform:
        return platform == "xcb"
    return not (environment.get("WAYLAND_DISPLAY") or environment.get("XDG_SESSION_TYPE") == "wayland")


def check_display(environment=None, plugin_path: Path | None = None) -> str | None:
    if not sys.platform.startswith("linux"):
        return None
    environment = os.environ if environment is None else environment
    if not uses_xcb(environment) or not shutil.which("ldd"):
        return None
    if plugin_path is None:
        package = importlib.util.find_spec("PySide6")
        if package is None or package.origin is None:
            return None  # The launcher handles installing the Python packages.
        plugin_path = Path(package.origin).parent / "Qt/plugins/platforms/libqxcb.so"
    if not plugin_path.is_file():
        return None
    try:
        result = subprocess.run(["ldd", str(plugin_path)], capture_output=True, text=True,
                                timeout=10, env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.TimeoutExpired):
        return None
    missing = sorted(set(re.findall(r"^\s*(\S+)\s+=>\s+not found\s*$", result.stdout, re.MULTILINE)))
    if not missing:
        return None
    message = ["Rewind IPTV needs additional Linux display libraries:", "  " + ", ".join(missing)]
    packages = sorted({DEBIAN_PACKAGES[name] for name in missing if name in DEBIAN_PACKAGES})
    if packages:
        message += ["", "On Ubuntu/Debian, install them with:", "  sudo apt install " + " ".join(packages)]
    if any(name not in DEBIAN_PACKAGES for name in missing):
        message += ["", "Install the remaining libraries using your distribution's package manager."]
    message += ["", "Then run ./launch.sh --demo again. Your Python packages are already installed."]
    return "\n".join(message)
