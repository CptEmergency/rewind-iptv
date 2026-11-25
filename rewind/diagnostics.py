"""Private, credential-free session reports and native crash detection."""

from __future__ import annotations

import argparse
import faulthandler
import json
import os
import platform
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import __version__


def write_json(path, value):
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.parent.chmod(0o700)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".report-", delete=False) as file:
            temporary = Path(file.name)
            os.fchmod(file.fileno(), 0o600)
            json.dump(value, file, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def data_path(arguments):
    from .settings import data_directory
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", type=Path)
    args, _ = parser.parse_known_args(arguments)
    return args.data_dir or data_directory()


def configure_playback(environment, *, linux, hardware=False, safe=False):
    """Set before importing Qt: an explicitly empty FFmpeg device list disables HW."""
    if linux and not hardware:
        environment.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "")
    if safe:
        environment["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] = ""
        environment["QT_OPENGL"] = "software"
        environment["QT_QUICK_BACKEND"] = "software"
        if linux:
            environment["LIBGL_ALWAYS_SOFTWARE"] = "1"


def show_report(directory):
    path = directory / "diagnostics/latest-report.json"
    try:
        report = json.loads(path.read_text())
    except (OSError, ValueError):
        report = {"status": "No completed session report yet. Start Rewind with launch.sh first."}
    print(json.dumps(report, indent=2))
    return 0


def safe_state(value):
    """Do not trust arbitrary or older state files when creating a shareable report."""
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in ("decoded_frames", "position_ms", "active_tiles", "peak_rss_kib"):
        if type(value.get(key)) is int:
            result[key] = value[key]
    for key in ("media_error", "hardware_decoding_disabled", "software_graphics_requested"):
        if type(value.get(key)) is bool:
            result[key] = value[key]
    for key, allowed in (("source_kind", {"xtream", "m3u", "demo", "none", "unknown"}),
                         ("section", {"live", "movies", "series", "multiview", "unknown"}),
                         ("display_backend", {"xcb", "wayland", "offscreen", "windows", "cocoa", "minimal", "unknown"})):
        if isinstance(value.get(key), str) and value[key] in allowed:
            result[key] = value[key]
    if isinstance(value.get("qt_version"), str) and re.fullmatch(r"\d+(?:\.\d+){1,3}", value["qt_version"]):
        result["qt_version"] = value["qt_version"]
    return result


class SessionRecorder:
    """Only known numeric/enumerated UI state is recorded. Never store media URLs."""
    def __init__(self):
        self.base = Path(os.environ["REWIND_DIAGNOSTIC_BASE"]) if os.environ.get("REWIND_DIAGNOSTIC_BASE") else None
        self.stack = None
        self.timer = None

    def __enter__(self):
        if self.base is not None:
            try:
                descriptor = os.open(str(self.base) + ".stack", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
                self.stack = os.fdopen(descriptor, "w")
                faulthandler.enable(file=self.stack, all_threads=True)
            except OSError:
                self.base = None
        return self

    def attach(self, window):
        if self.base is None:
            return
        from PySide6.QtCore import QTimer, qVersion
        self.qt = qVersion()
        self.timer = QTimer(window)
        self.timer.timeout.connect(lambda: self.update(window))
        self.timer.start(5000)
        self.update(window)

    def update(self, window):
        from PySide6.QtGui import QGuiApplication
        source_kind = window.source.kind if window.source else "none"
        value = {
            "qt_version": self.qt,
            "source_kind": source_kind if source_kind in {"xtream", "m3u", "demo", "none"} else "unknown",
            "section": window.active_section if window.active_section in {"live", "movies", "series", "multiview"} else "unknown",
            "decoded_frames": window.decoded_frames,
            "position_ms": window.player.position(),
            "active_tiles": sum(tile.channel is not None for tile in window.multiview.tiles),
            "media_error": bool(window.last_error),
            "hardware_decoding_disabled": os.environ.get("QT_FFMPEG_DECODING_HW_DEVICE_TYPES") == "",
            "software_graphics_requested": os.environ.get("LIBGL_ALWAYS_SOFTWARE") == "1" or os.environ.get("QT_OPENGL") == "software",
            "display_backend": QGuiApplication.platformName() if QGuiApplication.platformName() in {"xcb", "wayland", "offscreen", "windows", "cocoa", "minimal"} else "unknown",
        }
        try:
            import resource
            value["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        except ImportError:
            pass
        try:
            write_json(Path(str(self.base) + ".state"), value)
        except OSError:
            pass  # Diagnostics must never prevent playback.

    def __exit__(self, *_):
        if self.timer:
            self.timer.stop()
        if self.stack:
            faulthandler.disable()
            self.stack.close()


def supervise(command, directory, environment=None):
    """Observe native Qt/FFmpeg exits that Python exception handlers cannot catch."""
    environment = dict(os.environ if environment is None else environment)
    diagnostics = directory / "diagnostics"
    base = diagnostics / f"session-{time.time_ns()}-{os.getpid()}"
    writable = True
    try:
        diagnostics.mkdir(parents=True, exist_ok=True, mode=0o700)
        diagnostics.chmod(0o700)
        environment["REWIND_DIAGNOSTIC_BASE"] = str(base)
    except OSError:
        writable = False
        environment.pop("REWIND_DIAGNOSTIC_BASE", None)
    # Stderr is not retained: provider/FFmpeg diagnostics can contain secrets.
    # Only fixed error-category names enter the support report.
    tags = set()
    def inspect_stderr(stream):
        try:
            while chunk := stream.readline(4096):
                text = chunk.decode("utf-8", errors="replace")
                if re.search(r"error|fail|fatal|assert|segmentation|abort", text, re.I):
                    for tag in ("vaapi", "vdpau", "cuda", "vulkan", "opengl", "egl", "glx", "decoder", "audio", "network", "xcb"):
                        if re.search(r"\b" + tag + r"\b", text, re.I):
                            tags.add(tag)
                # Preserve useful terminal output while removing complete URLs.
                redacted = re.sub(r"(?:https?|rtsp|rtmp|file)://[^\s\"'<>]+", "[URL removed]", text, flags=re.I)
                try:
                    sys.stderr.write(redacted)
                except (OSError, AttributeError):
                    pass
        finally:
            stream.close()
    started = time.monotonic()
    child = subprocess.Popen(command, env=environment, stderr=subprocess.PIPE)
    reader = threading.Thread(target=inspect_stderr, args=(child.stderr,), daemon=True)
    reader.start()
    try:
        code = child.wait()
    except KeyboardInterrupt:
        child.send_signal(signal.SIGINT)
        code = child.wait()
    reader.join(timeout=2)
    report = {"report_version": 1, "app_version": __version__, "platform": sys.platform,
              "architecture": platform.machine(), "python_version": platform.python_version(),
              "elapsed_seconds": round(time.monotonic() - started, 1), "exit_code": code,
              "exit_reason": "normal" if code == 0 else "error", "stderr_error_categories": sorted(tags)}
    if code < 0:
        try:
            report["signal"] = signal.Signals(-code).name
        except ValueError:
            report["signal"] = "unknown"
        report["exit_reason"] = "signal"
    if writable:
        try:
            state_path = Path(str(base) + ".state")
            if state_path.is_file() and state_path.stat().st_size < 16384:
                report["playback"] = safe_state(json.loads(state_path.read_text()))
            stack_path = Path(str(base) + ".stack")
            report["native_stack_available"] = stack_path.exists() and stack_path.stat().st_size > 0
            write_json(diagnostics / "latest-report.json", report)
            sessions = sorted({path.name.rsplit(".", 1)[0] for path in diagnostics.glob("session-*.*")}, reverse=True)
            for name in sessions[5:]:
                for extension in (".state", ".stack"):
                    (diagnostics / (name + extension)).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
    return code if code >= 0 else 128 - code
