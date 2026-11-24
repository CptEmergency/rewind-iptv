import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rewind.install import install
from rewind.launcher import runtime_matches
from rewind import __version__


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="rewind-install-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.source = Path(__file__).resolve().parents[1]
        self.prefix = self.base / "Installed Rewind"
        self.desktop = self.base / "Desktop"
        self.data = self.base / "data"
        self.environment = patch.dict(os.environ, {"XDG_DATA_HOME": str(self.data)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        # Runtime installation is verified separately with a real fresh venv.
        self.prepare = patch("rewind.install.prepare_runtime", return_value=Path(sys.executable))
        self.prepare.start()
        self.addCleanup(self.prepare.stop)

    def test_install_and_update_keep_data_and_create_stable_shortcuts(self):
        settings = self.data / "rewind-iptv/source.json"
        settings.parent.mkdir(parents=True)
        settings.write_text('{"private":"unchanged"}')
        first = install(self.source, self.prefix, self.desktop)
        self.assertEqual((self.prefix / "current").resolve(), first)
        self.assertTrue((self.desktop / "Rewind IPTV.desktop").is_file())
        menu = self.data / "applications/rewind-iptv.desktop"
        self.assertIn(str(self.prefix / "launch.sh"), menu.read_text())
        self.assertNotIn(str(self.source), menu.read_text())
        self.assertEqual(settings.read_text(), '{"private":"unchanged"}')
        manifest = json.loads((first / "manifest.json").read_text())
        self.assertIn("assets/rewind.svg", manifest["sha256"])
        self.assertFalse((first / "source.json").exists())
        second = install(self.source, self.prefix, self.desktop)
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_dir())
        self.assertEqual((self.prefix / "current").resolve(), second)
        self.assertEqual(settings.read_text(), '{"private":"unchanged"}')

    def test_failed_runtime_setup_preserves_previous_release(self):
        previous = install(self.source, self.prefix, self.desktop)
        with patch("rewind.install.prepare_runtime", side_effect=RuntimeError("setup failed")):
            with self.assertRaises(RuntimeError):
                install(self.source, self.prefix, self.desktop)
        self.assertEqual((self.prefix / "current").resolve(), previous)
        self.assertEqual(list((self.prefix / "releases").iterdir()), [previous])

    def test_failed_shortcut_setup_restores_previous_release(self):
        previous = install(self.source, self.prefix, self.desktop)
        original_run = subprocess.run
        def run(command, **kwargs):
            if command[0] == "bash":
                raise subprocess.CalledProcessError(1, command)
            return original_run(command, **kwargs)
        with patch("rewind.install.subprocess.run", side_effect=run):
            with self.assertRaises(subprocess.CalledProcessError):
                install(self.source, self.prefix, self.desktop)
        self.assertEqual((self.prefix / "current").resolve(), previous)
        self.assertEqual(list((self.prefix / "releases").iterdir()), [previous])

    def test_version_command_needs_no_runtime(self):
        result = subprocess.run(["bash", str(self.source / "launch.sh"), "--version"],
                                env=dict(os.environ, REWIND_RUNTIME=str(self.base / "missing-runtime")),
                                capture_output=True, text=True, check=True)
        self.assertIn("Rewind IPTV " + __version__, result.stdout)
        self.assertFalse((self.base / "missing-runtime").exists())

    def test_incompatible_runtime_is_detected(self):
        requirements = self.base / "requirements.txt"
        requirements.write_text("PySide6-Essentials==0.0.0\n")
        self.assertFalse(runtime_matches(Path(sys.executable), requirements))


if __name__ == "__main__":
    unittest.main()
