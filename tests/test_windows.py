import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rewind.core import Source
from rewind.settings import data_directory, save_source
from rewind.startup import check_display
from rewind.windows_install import create_shortcuts, default_prefix, install


class WindowsCompatibilityTests(unittest.TestCase):
    def test_file_artwork_uses_the_platform_drive_letter_decoder(self):
        import threading
        from rewind.artwork import ASSETS, ImageJob
        path = ASSETS / "rewind.svg"
        with patch("rewind.artwork.url2pathname", return_value=str(path)) as decoder:
            job = ImageJob("fixture", "file:///C:/Rewind/assets/rewind.svg", None, threading.Event())
            self.assertEqual(job.download(), path.read_bytes())
            decoder.assert_called_once_with("/C:/Rewind/assets/rewind.svg")

    def test_windows_settings_use_local_app_data_instead_of_linux_xdg(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("rewind.settings.sys.platform", "win32"), \
                    patch.dict(os.environ, LOCALAPPDATA=directory, XDG_DATA_HOME="/ignored"):
                self.assertEqual(data_directory(), Path(directory) / "RewindIPTV/data")
            with patch("rewind.settings.sys.platform", "win32"), \
                    patch.dict(os.environ, LOCALAPPDATA="relative"):
                self.assertEqual(data_directory(), Path.home() / "AppData/Local/RewindIPTV/data")

    def test_source_save_without_posix_fchmod(self):
        with tempfile.TemporaryDirectory() as directory, patch("rewind.settings.os.fchmod", create=True) as permission:
            # Windows has no os.fchmod; exercise that branch without changing
            # the host's pathlib or tempfile platform implementation.
            original = hasattr
            with patch("rewind.settings.hasattr", side_effect=lambda obj, name: False if obj is os and name == "fchmod" else original(obj, name), create=True):
                path = Path(directory) / "source.json"
                save_source(path, Source("xtream", "https://example.com", "user", "pass"))
            self.assertIn('"username": "user"', path.read_text())
            permission.assert_not_called()

    def test_windows_never_runs_linux_display_checks(self):
        with patch("rewind.startup.sys.platform", "win32"), patch("rewind.startup.subprocess.run") as run:
            self.assertIsNone(check_display({"QT_QPA_PLATFORM": "xcb"}))
            run.assert_not_called()

    def test_shortcut_paths_are_passed_as_data(self):
        with patch.dict(os.environ, WINDIR="C:/Windows"), patch("rewind.windows_install.subprocess.run") as run:
            prefix = Path("/Users/A & B's café/Rewind")
            release = prefix / "releases/0.5.0-first"
            create_shortcuts(prefix, release)
            command = run.call_args.args[0]
            self.assertEqual(command[-2:], ["-File", str(release / "windows-shortcuts.ps1")])
            self.assertNotIn("-Command", command)
            self.assertEqual(run.call_args.kwargs["env"]["REWIND_INSTALL_PREFIX"], str(prefix))


class WindowsInstallationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="rewind-win-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "extracted"
        self.root.mkdir()
        self.prefix = self.base / "Programs/A & B's Rewind"
        for name in ("rewind", "assets", "runtime"):
            (self.root / name).mkdir()
        (self.root / "runtime/python.exe").write_bytes(b"MZ runtime fixture")
        (self.root / "rewind/__init__.py").write_text("version='test'")
        for name in ("windows-bootstrap.py", "windows-shortcuts.ps1", "README-WINDOWS.txt", "LICENSE",
                     "requirements.txt", "requirements-windows.txt", "windows-runtime-lock.json", "bundle-manifest.json", "Start Rewind.cmd", "Start Rewind.vbs"):
            (self.root / name).write_text(name)
        self.shortcuts = patch("rewind.windows_install.create_shortcuts")
        self.mock_shortcuts = self.shortcuts.start()
        self.addCleanup(self.shortcuts.stop)
        self.runtime = patch("rewind.windows_install.subprocess.run")
        self.mock_runtime = self.runtime.start()
        self.addCleanup(self.runtime.stop)

    def test_install_update_preserves_data_and_keeps_previous_release(self):
        data = self.base / "RewindIPTV/data/source.json"
        data.parent.mkdir(parents=True)
        data.write_text("remembered account")
        first = install(self.root, self.prefix)
        self.assertEqual((self.prefix / "current.txt").read_text().strip(), first.name)
        self.assertEqual((self.prefix / "Start Rewind.vbs").read_text(), "Start Rewind.vbs")
        self.assertEqual((first / "runtime/python.exe").read_bytes(), b"MZ runtime fixture")
        second = install(self.root, self.prefix)
        self.assertNotEqual(first, second)
        self.assertEqual((self.prefix / "current.txt").read_text().strip(), second.name)
        self.assertTrue(first.is_dir())
        self.assertEqual(data.read_text(), "remembered account")
        self.assertFalse((second / "source.json").exists())
        self.mock_shortcuts.assert_called_with(self.prefix.resolve(), second)
        self.assertIn("QtMultimedia", self.mock_runtime.call_args.args[0][-1])

    def test_failed_runtime_check_keeps_previous_install(self):
        first = install(self.root, self.prefix)
        self.mock_runtime.side_effect = subprocess.CalledProcessError(1, "runtime import check")
        with self.assertRaises(subprocess.CalledProcessError):
            install(self.root, self.prefix)
        self.assertEqual((self.prefix / "current.txt").read_text().strip(), first.name)
        self.assertEqual(list((self.prefix / "releases").iterdir()), [first])

    def test_failed_shortcut_creation_rolls_back_pointer(self):
        first = install(self.root, self.prefix)
        self.mock_shortcuts.side_effect = OSError("shortcut failed")
        with self.assertRaises(OSError):
            install(self.root, self.prefix)
        self.assertEqual((self.prefix / "current.txt").read_text().strip(), first.name)
        self.assertEqual(list((self.prefix / "releases").iterdir()), [first])

    def test_first_install_failure_leaves_no_active_release(self):
        self.mock_shortcuts.side_effect = OSError("shortcut failed")
        with self.assertRaises(OSError):
            install(self.root, self.prefix)
        self.assertFalse((self.prefix / "current.txt").exists())
        self.assertFalse((self.prefix / "releases").exists())
        self.assertFalse((self.prefix / "Start Rewind.vbs").exists())

    def test_install_rejects_a_folder_with_unrelated_files(self):
        self.prefix.mkdir(parents=True)
        user_file = self.prefix / "notes.txt"
        user_file.write_text("keep this")
        with self.assertRaisesRegex(ValueError, "Choose an empty folder"):
            install(self.root, self.prefix)
        self.assertEqual(list(self.prefix.iterdir()), [user_file])

    def test_missing_runtime_and_install_inside_download_are_rejected(self):
        with self.assertRaises(ValueError):
            install(self.root, self.root / "installed")
        (self.root / "runtime/python.exe").unlink()
        with self.assertRaises(ValueError):
            install(self.root, self.prefix)
        self.assertFalse(self.prefix.exists())

    def test_default_prefix_uses_local_app_data(self):
        with patch.dict(os.environ, LOCALAPPDATA=str(self.base)):
            self.assertEqual(default_prefix(), self.base / "Programs/RewindIPTV")

    def test_demo_uses_bundled_video_without_ffmpeg(self):
        from rewind.demo import create_demo
        with patch("rewind.demo.__file__", str(self.root / "rewind/demo.py")), \
                patch("rewind.demo.shutil.which", return_value=None), \
                patch("rewind.demo.subprocess.run") as run:
            (self.root / "assets/demo.mp4").write_bytes(b"bundled demo fixture")
            data = self.base / "demo-data"
            data.mkdir()
            source, channels, guide = create_demo(data)
            self.assertEqual((data / "demo.mp4").read_bytes(), b"bundled demo fixture")
            self.assertEqual(len(channels), 3)
            self.assertTrue(guide)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
