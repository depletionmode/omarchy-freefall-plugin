"""Offline keyword tests. None of these commands can open a microphone."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import wave

LISTEN = Path(__file__).resolve().parents[1] / "wake/listen"


class Wake(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.env = dict(os.environ, XDG_CACHE_HOME=temp.name, PULSE_SERVER=f"unix:{temp.name}/invalid")

    def listen(self, phrase, pcm=b"", level="low"):
        return subprocess.run(
            [LISTEN, "--stdin", level, phrase],
            env=self.env, cwd=self.cwd, input=pcm, capture_output=True, timeout=10,
        )

    def test_rejects_invalid_settings_before_capture(self):
        for phrase in ["", "a", "hi 2", "Hi; touch PWNED", "one " * 7, "hello " + "x" * 60]:
            result = self.listen(phrase)
            self.assertEqual(result.returncode, 21)
            self.assertFalse(result.stdout)
        self.assertNotEqual(self.listen("hello world", level="extreme").returncode, 0)
        self.assertFalse((self.cwd / "PWNED").exists())

    def test_missing_package_reports_error_without_capture(self):
        self.env.update(PKG_CONFIG_LIBDIR=str(self.cwd), PKG_CONFIG_PATH="")
        result = self.listen("Hey Skydive")
        self.assertEqual(result.returncode, 20)
        self.assertFalse(result.stdout)

    def test_recognize_phrase_after_unrelated_speech(self):
        if not shutil.which("flite") or not shutil.which("pkg-config"):
            self.skipTest("Requires flite and pkgconf")
        if subprocess.call(["pkg-config", "--exists", "pocketsphinx", "libpulse-simple"]):
            self.skipTest("Requires pocketsphinx and libpulse")

        def speak(words):
            path = self.cwd / "voice.wav"
            subprocess.run(["flite", "-voice", "kal16", "-t", words, "-o", path], check=True)
            with wave.open(str(path)) as audio:
                self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (16000, 1, 2))
                return bytes(16000) + audio.readframes(audio.getnframes()) + bytes(24000)

        wrong = speak("Hey Skype")
        correct = speak("Hey Skydive")
        self.assertEqual(self.listen("unknown fffxxxzzz").returncode, 21)
        self.assertEqual(self.listen("Hey Skydive", wrong).returncode, 1)
        self.assertEqual(self.listen("Hello Computer", correct).returncode, 1)
        for level in ("low", "medium", "high"):
            result = self.listen("  HEY  Skydive ", wrong + correct, level)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [b"listening", b"match"])
