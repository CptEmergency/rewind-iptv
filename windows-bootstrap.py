"""Entry point for the bundled Windows interpreter; no system Python needed."""

import os
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    sys.path.insert(0, str(root))
    # pythonw has no console streams. Qt/FFmpeg diagnostics must not expose URLs
    # in a persistent log or fail when a library tries to write a diagnostic.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        if "--install" in sys.argv[1:]:
            import argparse
            from rewind.windows_install import install

            parser = argparse.ArgumentParser()
            parser.add_argument("--install", action="store_true")
            parser.add_argument("--install-dir", type=Path)
            args = parser.parse_args()
            try:
                install(root, args.install_dir)
            except (OSError, ValueError) as error:
                print(f"Installation failed: {error}", file=sys.stderr)
                return 1
            return 0
        from rewind.__main__ import main as player
        return player()
    except Exception:
        message = ("Rewind IPTV could not start. Extract the entire Windows ZIP, "
                   "then try again. Close the app before installing an update. "
                   "Use Start Rewind.cmd to check that the bundled runtime is present.")
        print(message, file=sys.stderr)
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "Rewind IPTV", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
