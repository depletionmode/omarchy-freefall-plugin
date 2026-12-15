"""Set FREEFALL_TEST_BIN to the patched freefall binary for this offline test.

Requires sway, grim and python-pillow. No host display, input, mic or login is used.
"""

import io
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


@unittest.skipUnless(
    os.getenv("FREEFALL_TEST_BIN"), "Set FREEFALL_TEST_BIN for Wayland"
)
class WaylandOverlay(unittest.TestCase):
    def test_type_in_hold_and_automatic_clear(self):
        from PIL import Image, ImageChops

        binary = Path(os.environ["FREEFALL_TEST_BIN"]).resolve(strict=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        env = {
            "PATH": "/usr/bin",
            "HOME": tmp.name,
            "XDG_RUNTIME_DIR": tmp.name,
            "WLR_BACKENDS": "headless",
            "WLR_HEADLESS_OUTPUTS": "1",
            "WLR_RENDERER": "pixman",
            "WLR_LIBINPUT_NO_DEVICES": "1",
            "YDOTOOL_SOCKET": str(home / "blocked"),
            "PULSE_SERVER": f"unix:{home}/blocked",
        }

        def start(*args):
            proc = subprocess.Popen(args, env=env, stdout=subprocess.DEVNULL)
            self.addCleanup(proc.wait, timeout=3)
            self.addCleanup(proc.terminate)
            return proc

        config = home / "sway.conf"
        config.write_text(
            "xwayland disable\nswaybg_command -\noutput * mode 1280x720\nseat seat0 fallback true\n"
        )
        server = start("sway", "-c", config)
        for _ in range(100):
            self.assertIsNone(server.poll(), "Headless Sway exited")
            socket = next((p for p in home.glob("wayland-*") if p.is_socket()), None)
            ipc = home / f"sway-ipc.{os.getuid()}.{server.pid}.sock"
            if socket and ipc.is_socket():
                env.update(WAYLAND_DISPLAY=socket.name, SWAYSOCK=str(ipc))
                break
            time.sleep(0.05)
        else:
            self.fail("No private Wayland display")

        def frame():
            data = subprocess.check_output(
                ["grim", "-o", "HEADLESS-1", "-"], env=env, timeout=3
            )
            return Image.open(io.BytesIO(data)).convert("RGB")

        before = frame()
        preview = start(binary, "--mode", "linux", "--preview")
        for _ in range(60):
            self.assertIsNone(preview.poll(), "Preview exited before drawing")
            first = ImageChops.difference(frame(), before).getbbox()
            if first:
                break
            time.sleep(0.02)
        else:
            self.fail("No caption appeared")
        time.sleep(1.2)
        full = ImageChops.difference(frame(), before).getbbox()
        self.assertIsNotNone(full)
        self.assertGreater(full[2] - full[0], first[2] - first[0])
        self.assertAlmostEqual((full[0] + full[2]) / 2, 640, delta=8)
        self.assertLess(full[1], 40)
        time.sleep(4.2)
        self.assertIsNone(ImageChops.difference(frame(), before).getbbox())
        self.assertIsNone(preview.poll(), "Preview must clear before it exits")
        self.assertEqual(preview.wait(timeout=3), 0)
