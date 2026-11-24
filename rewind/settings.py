"""Stable data paths and crash-safe storage for remembered source details."""

import json
import os
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path


def data_directory():
    if sys.platform == "win32":
        configured = os.environ.get("LOCALAPPDATA", "")
        base = Path(configured) if configured and Path(configured).is_absolute() else Path.home() / "AppData/Local"
        return base / "RewindIPTV" / "data"
    configured = os.environ.get("XDG_DATA_HOME", "")
    base = Path(configured) if configured and Path(configured).is_absolute() else Path.home() / ".local/share"
    return base / "rewind-iptv"


def save_source(path, source):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".source-", suffix=".tmp",
                                         dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            if hasattr(os, "fchmod"):
                os.fchmod(file.fileno(), 0o600)
            json.dump(asdict(source), file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
