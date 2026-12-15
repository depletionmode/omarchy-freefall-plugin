"""Exercise the real build script against a changing, offline Git remote."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class Update(unittest.TestCase):
    def test_pin_survives_upstream_changes_and_failed_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            upstream = root / "upstream"
            out = root / "data/omarchy-freefall-plugin"
            env = {
                "HOME": tmp,
                "PATH": f"{tmp}:/usr/bin",
                "XDG_CACHE_HOME": str(root / "cache"),
                "XDG_DATA_HOME": str(root / "data"),
                "GIT_ALLOW_PROTOCOL": "file",
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"url.{upstream.as_uri()}.insteadOf",
                "GIT_CONFIG_VALUE_0": "https://github.com/colonelpanic8/freefall.git",
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.org",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.org",
            }
            upstream.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", *args], cwd=upstream, env=env, text=True
                ).strip()

            def commit(version):
                (upstream / "version").write_text(version)
                git("add", ".")
                git("commit", "-qm", version)
                return git("rev-parse", "HEAD")

            def update(success=True):
                result = subprocess.run(
                    [root / "build"],
                    cwd=root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                return result.stdout

            git("init", "-q", "-b", "trunk")
            (upstream / "src").mkdir()
            (upstream / "src/main.rs").write_text("before\n")
            (upstream / "scripts").mkdir()
            (upstream / "scripts/prepare-deps.sh").write_text(
                "grep -qx after src/main.rs\n"
            )
            shutil.copy(Path(__file__).resolve().parents[1] / "build", root)
            (root / "renderer").mkdir()
            (root / "renderer/omarchy.rs").touch()
            (root / "omarchy.patch").write_text(
                "--- a/src/main.rs\n+++ b/src/main.rs\n@@ -1 +1 @@\n-before\n+after\n"
            )
            cargo = root / "cargo"
            cargo.write_text(
                """#!/bin/sh
set -eu
if [ "$1" = test ]; then test ! -f fail; exit; fi
mkdir -p "$CARGO_TARGET_DIR/release"
for tool in freefall freefall-rtc freefall-wayland; do
  cp version "$CARGO_TARGET_DIR/release/$tool"
done
"""
            )
            cargo.chmod(0o755)

            first = commit("one")
            pin = root / "FREEFALL_REVISION"
            pin.write_text(first)
            update()
            self.assertEqual((out / "revision").read_text().strip(), first)
            self.assertIn("already uses", update())
            git("switch", "-qc", "new-default")
            second = commit("two")
            self.assertIn("already uses", update())
            self.assertEqual((out / "bin/freefall").read_text(), "one")
            pin.write_text(second)
            update()
            self.assertEqual((out / "revision").read_text().strip(), second)
            self.assertEqual((out / "bin/freefall").read_text(), "two")

            (upstream / "fail").touch()
            pin.write_text(commit("failing tests"))
            update(success=False)
            (upstream / "fail").unlink()
            (upstream / "src/main.rs").write_text("incompatible\n")
            pin.write_text(commit("incompatible patch"))
            update(success=False)
            self.assertEqual((out / "revision").read_text().strip(), second)
            self.assertEqual((out / "bin/freefall").read_text(), "two")
