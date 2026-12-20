"""Run the real Omarchy service offscreen with local, synthetic child processes."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("quickshell"), "Requires Quickshell")
class Service(unittest.TestCase):
    def test_wake_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for name in ["Service.qml", "WakeListener.qml"]:
                shutil.copy(ROOT / name, home)
            (home / "Desktop.qml").write_text("import QtQuick\nItem { signal toggle() }")
            (home / "wake").mkdir()
            for name, script in {
                "wake/listen": """
                    echo "$@" >>"$HOME/heard"
                    test ! -e "$HOME/live" || exit 13
                    if [[ $1 == --prepare ]]; then
                        # Setup output can never count as a wake event.
                        echo listening
                        echo match
                        sleep 0.4
                        if [[ ! -e $HOME/failed ]]; then
                            touch "$HOME/failed"
                            exit 24
                        fi
                        touch "$HOME/model"
                        exit 0
                    fi
                    [[ $* != *"Missing Package" ]] || exit 20
                    [[ $* != *"First Download" || -e $HOME/model ]] || exit 24
                    touch "$HOME/listening"
                    trap 'rm -f "$HOME/listening"' EXIT
                    trap 'exit 15' TERM
                    echo listening
                    if [[ $1 == --test ]]; then
                        echo 'level 67'
                        echo speech
                        sleep 0.15
                        echo miss
                        sleep 0.15
                        echo heard
                    else
                        sleep 0.25
                        echo match
                    fi
                """,
                "omarchy-freefall-plugin": """
                    test ! -e "$HOME/listening" || exit 14
                    echo "$@" >>"$HOME/starts"
                    if [[ $(wc -l <"$HOME/starts") == 4 ]]; then exit 77; fi
                    touch "$HOME/live"
                    trap 'rm -f "$HOME/live"' EXIT
                    trap 'exit 15' TERM
                    echo ready
                    read -r line
                """,
            }.items():
                exe = home / name
                exe.write_text("#!/bin/bash\n" + script)
                exe.chmod(0o755)
            shutil.copy(ROOT / "tests/lifecycle.qml", home / "shell.qml")
            env = dict(
                PATH=os.environ["PATH"], HOME=tmp, XDG_RUNTIME_DIR=tmp,
                QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                PULSE_SERVER=f"unix:{tmp}/invalid",
            )
            result = subprocess.run(
                ["quickshell", "-p", tmp, "--no-color"],
                env=env, cwd=tmp, text=True, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=20,
            )
            self.assertIn("LIFECYCLE_OK", result.stdout, result.stdout[-1800:])
            self.assertEqual(
                (home / "starts").read_text().splitlines(),
                ["--bar"] * 4,
            )
            self.assertEqual(
                (home / "heard").read_text().splitlines(),
                ["--test low Hey Skydive", "low Hey Skydive", "low Hey Skydive", "medium Hello Computer",
                 "--test medium Missing Package", "--test medium First Download", "--prepare",
                 "--test medium First Download", "--prepare", "medium First Download"],
            )
            self.assertFalse((home / "listening").exists())
            self.assertFalse((home / "live").exists())
