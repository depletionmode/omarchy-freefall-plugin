"""Offline launcher checks. No Codex credentials, desktop or microphone required."""

import fcntl
import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class VoiceLauncher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.exe = self.root / "omarchy-freefall-plugin"
        shutil.copy(
            Path(__file__).resolve().parents[1] / "omarchy-freefall-plugin", self.exe
        )
        (self.root / "bin").mkdir()
        data = self.root / "data" / "omarchy-freefall-plugin"
        data.mkdir(parents=True)
        (data / "bin").symlink_to(self.root / "bin")
        self.stub("freefall-rtc", "exit 0")
        self.stub("freefall-wayland", "exit 0")
        digest = hashlib.sha256(self.exe.read_bytes()).hexdigest()
        (data / "sources.sha256").write_text(f"{digest}  omarchy-freefall-plugin\n")
        self.env = {
            "XDG_DATA_HOME": str(self.root / "data"),
            "PATH": f"{self.root}/bin:/usr/bin",
            "XDG_RUNTIME_DIR": str(self.root),
        }
        self.stub("omarchy-shell", 'echo "$@"')
        self.stub(
            "freefall",
            'echo "$@" > "$XDG_RUNTIME_DIR/args"; echo PRIVATE; echo "[READY] ok"; read -r line; echo "$line" > "$XDG_RUNTIME_DIR/action"',
        )
        for name in ["ydotool", "ydotoold"]:
            self.stub(name, 'echo called > "$XDG_RUNTIME_DIR/global-input"; exit 1')

    def stub(self, name, body):
        path = self.root / "bin" / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def invoke(self, *args):
        return subprocess.check_output(
            [self.exe, *args], env=self.env, text=True, input="/clear\n", timeout=5
        ).strip()

    def test_update_and_revision_are_offline_from_skydive(self):
        script = self.root / "build"
        script.write_text(
            '#!/bin/sh\necho updated > "$XDG_DATA_HOME/omarchy-freefall-plugin/revision"\n'
        )
        script.chmod(0o755)
        self.assertEqual(self.invoke("--update"), "")
        self.assertEqual(self.invoke("--revision"), "updated")
        self.assertFalse((self.root / "args").exists())

    def test_panel_is_not_live_until_explicit_start(self):
        self.assertEqual(self.invoke(), "omarchy-freefall-plugin panel")
        self.assertEqual(self.invoke("--toggle"), "omarchy-freefall-plugin voice")
        self.assertEqual(self.invoke("--stop"), "omarchy-freefall-plugin stop")

    def test_voice_control_and_private_output(self):
        self.assertEqual(self.invoke("--bar"), "ready")
        args = (self.root / "args").read_text().split()
        self.assertFalse((self.root / "global-input").exists())
        self.assertIn("--mic", args)
        self.assertIn("--interactive", args)
        self.assertIn("--omarchy", args)
        self.assertEqual(args[args.index("--monitors") + 1], "focused")
        self.assertIn("--no-hyprland-bindings", args)
        self.assertIn("--no-wake-word", args)
        self.assertIn("--no-planner", args)
        self.assertEqual((self.root / "action").read_text().strip(), "/clear")
        self.assertTrue((self.root / "omarchy-freefall-plugin.lock").exists())
        self.assertFalse(list(self.root.glob("omarchy-freefall-plugin-*")))

    def test_first_run_builds_without_sharing(self):
        (self.root / "data/omarchy-freefall-plugin/sources.sha256").unlink()
        script = self.root / "build"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        self.assertEqual(self.invoke("--bar"), "building")
        self.assertFalse((self.root / "args").exists())

    def test_concurrent_session_is_blocked_before_sharing(self):
        with (self.root / "omarchy-freefall-plugin.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(subprocess.CalledProcessError) as caught:
                self.invoke("--bar")
        self.assertEqual(caught.exception.returncode, 73)
        self.assertFalse((self.root / "args").exists())

    def test_overlay_failure_is_reported(self):
        self.stub("freefall", 'echo "[OVERLAY] Unavailable"')
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            self.invoke("--bar")
        self.assertEqual(caught.exception.returncode, 74)

    def test_diagnostic_modes(self):
        for flag, expected in [
            ("--preview", "--mode linux --preview --no-mic"),
            ("--probe", "--probe"),
            ("--sandbox", "--mode sandbox --omarchy --no-mic"),
        ]:
            with self.subTest(flag=flag):
                self.invoke(flag)
                self.assertEqual((self.root / "args").read_text().strip(), expected)

    def test_forbidden_offer_is_reported_without_private_output(self):
        error = "freefall: Skydive offer failed (HTTP 403 Forbidden)"
        for line, code in [(error, 77), ("[TEXT] " + error, 1)]:
            with self.subTest(line=line):
                self.stub("freefall", f'echo PRIVATE; echo "{line}" >&2; exit 1')
                with self.assertRaises(subprocess.CalledProcessError) as caught:
                    self.invoke("--bar")
                self.assertEqual(caught.exception.returncode, code)
                self.assertEqual(caught.exception.output, "")


if __name__ == "__main__":
    unittest.main()
