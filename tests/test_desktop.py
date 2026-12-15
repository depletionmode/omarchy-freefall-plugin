"""Exercise the link lifecycle in an isolated home directory."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class Desktop(unittest.TestCase):
    def test_links_survive_reload_and_respect_existing_files(self):
        plugin = Path(__file__).resolve().parents[1]
        script = (plugin / "Desktop.qml").read_text().split("const script = `", 1)[1].split("`", 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            name = "omarchy-freefall-plugin"
            executable = home / ".local/bin" / name
            desktop = home / "app data/applications" / f"{name}.desktop"
            env = {
                "HOME": tmp,
                "XDG_RUNTIME_DIR": tmp,
                "XDG_DATA_HOME": str(home / "app data"),
                "PATH": "/usr/bin",
            }

            def links(owner, action):
                subprocess.run(
                    ["bash", "-c", script, "test", plugin, owner, action],
                    env=env, check=True, timeout=3,
                )

            links("first", "enable")
            links("second", "enable")
            links("first", "disable")
            self.assertEqual(executable.resolve(strict=True), plugin / name)
            self.assertEqual(desktop.resolve(strict=True), plugin / desktop.name)
            links("second", "disable")
            self.assertFalse(executable.is_symlink())
            self.assertFalse(desktop.is_symlink())

            executable.write_text("custom executable")
            desktop.symlink_to(home / "some other launcher")
            links("third", "enable")
            links("third", "disable")
            self.assertEqual(executable.read_text(), "custom executable")
            self.assertEqual(desktop.readlink(), home / "some other launcher")
