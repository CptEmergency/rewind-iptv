import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rewind.startup import check_display, uses_xcb


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.plugin = Path(self.directory.name) / "libqxcb.so"
        self.plugin.touch()

    def test_missing_cursor_reports_package_instead_of_starting_qt(self):
        result = subprocess.CompletedProcess([], 0, "\tlibxcb-cursor.so.0 => not found\n\tlibxkbcommon-x11.so.0 => not found\n")
        with patch("rewind.startup.shutil.which", return_value="/usr/bin/ldd"), \
                patch("rewind.startup.subprocess.run", return_value=result):
            message = check_display({"QT_QPA_PLATFORM": "xcb"}, self.plugin)
        self.assertIn("sudo apt install libxcb-cursor0 libxkbcommon-x11-0", message)
        self.assertIn("Python packages are already installed", message)

    def test_cli_returns_a_clean_error_before_gui_imports(self):
        from rewind.__main__ import main
        output = io.StringIO()
        with patch("sys.argv", ["rewind", "--demo"]), \
                patch("rewind.startup.check_display", return_value="Install libxcb-cursor0"), \
                contextlib.redirect_stderr(output):
            self.assertEqual(main(), 2)
        self.assertIn("Install libxcb-cursor0", output.getvalue())

    def test_other_platforms_do_not_require_xcb(self):
        for environment in ({"QT_QPA_PLATFORM": "offscreen"}, {"QT_QPA_PLATFORM": "wayland"},
                            {"WAYLAND_DISPLAY": "wayland-0"}, {"XDG_SESSION_TYPE": "wayland"}):
            with self.subTest(environment=environment), patch("rewind.startup.subprocess.run") as run:
                self.assertIsNone(check_display(environment, self.plugin))
                run.assert_not_called()
        self.assertTrue(uses_xcb({"QT_QPA_PLATFORM": "xcb", "WAYLAND_DISPLAY": "wayland-0"}))

    def test_installed_dependencies_allow_startup(self):
        result = subprocess.CompletedProcess([], 0, "\tlibxcb-cursor.so.0 => /usr/lib/libxcb-cursor.so.0 (0x123)\n")
        with patch("rewind.startup.shutil.which", return_value="/usr/bin/ldd"), \
                patch("rewind.startup.subprocess.run", return_value=result):
            self.assertIsNone(check_display({}, self.plugin))

    def test_unknown_missing_library_is_reported(self):
        result = subprocess.CompletedProcess([], 0, "\tlibUnusual.so.7 => not found\n")
        with patch("rewind.startup.shutil.which", return_value="/usr/bin/ldd"), \
                patch("rewind.startup.subprocess.run", return_value=result):
            message = check_display({}, self.plugin)
        self.assertIn("libUnusual.so.7", message)
        self.assertIn("distribution's package manager", message)


if __name__ == "__main__":
    unittest.main()
