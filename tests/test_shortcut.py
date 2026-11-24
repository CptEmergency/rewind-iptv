import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class ShortcutTests(unittest.TestCase):
    def test_install_creates_folder_and_menu_shortcuts_with_absolute_paths(self):
        with tempfile.TemporaryDirectory(prefix="rewind-shortcut-") as temporary:
            root = Path(temporary)
            app = root / "Rewind TV"
            app.mkdir()
            launcher = app / "launch.sh"
            launcher.write_text("#!/bin/sh\nexit 0\n")
            script = Path(__file__).resolve().parents[1] / "install-shortcut.sh"
            shutil.copyfile(script, app / script.name)
            environment = dict(os.environ, XDG_DATA_HOME=str(root / "data"))
            result = subprocess.run(["bash", str(app / script.name)], env=environment,
                                    capture_output=True, text=True, check=True)
            folder = app / "Start Rewind.desktop"
            menu = root / "data/applications/rewind-iptv.desktop"
            self.assertEqual(folder.read_bytes(), menu.read_bytes())
            self.assertIn(f'Exec=/bin/bash "{launcher}"\n', folder.read_text())
            self.assertIn(f"Path={app}\n", folder.read_text())
            self.assertNotIn("--demo", folder.read_text())
            self.assertIn("Applications menu", result.stdout)
            self.assertTrue(launcher.stat().st_mode & 0o100)
            self.assertTrue(folder.stat().st_mode & 0o100)
            # Rerunning after moving the app updates the installed menu entry.
            moved = root / "Moved Rewind"
            app.rename(moved)
            subprocess.run(["bash", str(moved / script.name)], env=environment,
                           capture_output=True, text=True, check=True)
            self.assertIn(f'Exec=/bin/bash "{moved / "launch.sh"}"\n', menu.read_text())

    def test_wrong_folder_explains_where_to_put_installer(self):
        with tempfile.TemporaryDirectory(prefix="rewind-shortcut-") as temporary:
            script = Path(__file__).resolve().parents[1] / "install-shortcut.sh"
            copy = Path(temporary) / script.name
            shutil.copyfile(script, copy)
            result = subprocess.run(["bash", str(copy)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("beside launch.sh", result.stderr)


if __name__ == "__main__":
    unittest.main()
