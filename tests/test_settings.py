import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rewind.core import Source
from rewind.settings import data_directory, save_source


class SettingsTests(unittest.TestCase):
    def test_atomic_source_save_has_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.json"
            save_source(path, Source("xtream", "http://example.com", "user", "pass"))
            self.assertEqual(json.loads(path.read_text())["username"], "user")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_failed_save_keeps_the_previous_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.json"
            path.write_text("previous source")
            with patch("rewind.settings.os.replace", side_effect=OSError("interrupted save")):
                with self.assertRaises(OSError):
                    save_source(path, Source())
            self.assertEqual(path.read_text(), "previous source")
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_empty_and_relative_xdg_data_home_use_the_default(self):
        expected = Path.home() / ".local/share/rewind-iptv"
        for value in ("", "relative/path"):
            with self.subTest(value=value), patch.dict(os.environ, {"XDG_DATA_HOME": value}):
                self.assertEqual(data_directory(), expected)


if __name__ == "__main__":
    unittest.main()
