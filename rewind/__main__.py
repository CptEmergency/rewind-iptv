import argparse
import os
import sys
from pathlib import Path


def main():
    from . import __version__
    parser = argparse.ArgumentParser(description="Rewind IPTV — desktop player with three-day catch-up")
    parser.add_argument("--version", action="version", version="Rewind IPTV " + __version__)
    parser.add_argument("--demo", action="store_true", help="Start with local test video and sample guide")
    parser.add_argument("--data-dir", type=Path, help="Override the local settings and guide directory")
    parser.add_argument("--diagnostics", action="store_true", help="Print the last credential-free exit report")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--safe-playback", action="store_true", help="Use software decoding and graphics for playback compatibility")
    modes.add_argument("--hardware-decoding", action="store_true", help="Allow automatic hardware decoding (Linux defaults to software decoding)")
    args = parser.parse_args()
    from .diagnostics import configure_playback, show_report
    from .settings import data_directory
    directory = args.data_dir or data_directory()
    if args.diagnostics:
        return show_report(directory)
    configure_playback(os.environ, linux=sys.platform.startswith("linux"), hardware=args.hardware_decoding, safe=args.safe_playback)
    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")
    os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
    # PipeWire's PulseAudio compatibility service also supports this backend.
    if sys.platform.startswith("linux"):
        os.environ.setdefault("QT_AUDIO_BACKEND", "pulseaudio")
    from .startup import check_display
    if problem := check_display():
        print(problem, file=sys.stderr)
        return 2
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    from .diagnostics import SessionRecorder
    with SessionRecorder() as diagnostics:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QIcon
        from .app import MainWindow
        app = QApplication(sys.argv[:1])
        app.setApplicationName("Rewind IPTV")
        app.setApplicationVersion(__version__)
        app.setDesktopFileName("rewind-iptv")
        app.setWindowIcon(QIcon(str(Path(__file__).resolve().parents[1] / "assets/rewind.svg")))
        window = MainWindow(directory)
        diagnostics.attach(window)
        window.show()
        window.load_demo() if args.demo else window.restore_source()
        result = app.exec()
        if diagnostics.base is not None:
            diagnostics.update(window)
        return result


if __name__ == "__main__":
    sys.exit(main())
