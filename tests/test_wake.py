"""Offline keyword tests. None of these commands can open a microphone."""

from array import array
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

    def listen(self, phrase, pcm=b"", level="low", *, testing=False):
        return subprocess.run(
            [LISTEN, "--stdin", *(["--test"] if testing else []), level, phrase],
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

    def speak(self, words, voice="kal16", attenuate=1):
        if not shutil.which("flite") or not shutil.which("pkg-config"):
            self.skipTest("Requires flite and pkgconf")
        if subprocess.call(["pkg-config", "--exists", "pocketsphinx", "libpulse-simple"]):
            self.skipTest("Requires pocketsphinx and libpulse")

        path = self.cwd / "voice.wav"
        subprocess.run(["flite", "-voice", voice, "-t", words, "-o", path], check=True)
        with wave.open(str(path)) as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()), (16000, 1, 2))
            samples = array("h", audio.readframes(audio.getnframes()))
            if attenuate > 1:
                samples = array("h", (int(v / attenuate) for v in samples))
            return bytes(16000) + samples.tobytes() + bytes(24000)

    def test_recognize_phrase_after_unrelated_speech(self):
        wrong = self.speak("Hey Skype")
        correct = self.speak("Hey Skydive")
        self.assertEqual(self.listen("unknown fffxxxzzz").returncode, 21)
        self.assertEqual(self.listen("Hey Skydive", wrong).returncode, 1)
        self.assertEqual(self.listen("Hello Computer", correct).returncode, 1)
        for level in ("low", "medium", "high"):
            result = self.listen("  HEY  Skydive ", wrong + correct, level)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [b"listening", b"match"])

    def test_medium_handles_different_audio_frame_offsets(self):
        # The same spoken phrase used to fail depending on where it fell
        # inside the microphone's 30 ms input frame.
        samples = self.speak("Hey Skydive")
        for offset in (0, 30, 60, 90, 120, 180, 360):
            with self.subTest(offset=offset):
                result = self.listen("Hey Skydive", bytes(2 * offset) + samples, "medium")
                self.assertEqual(result.stdout.splitlines(), [b"listening", b"match"])

    def test_panel_reports_quiet_speech_without_arming(self):
        quiet = self.speak("Hey Skydive", attenuate=22)
        result = self.listen("Hey Skydive", quiet, "medium", testing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = result.stdout.splitlines()
        self.assertEqual([e for e in events if not e.startswith(b"level ")],
                         [b"listening", b"speech", b"heard"])
        levels = [int(e.split()[1]) for e in events if e.startswith(b"level ")]
        self.assertEqual(min(levels), 0)
        self.assertTrue(0 < max(levels) <= 100)
        self.assertLessEqual(len(levels), len(quiet) // 3200)
        armed = self.listen("Hey Skydive", quiet, "medium")
        self.assertEqual(armed.stdout.splitlines(), [b"listening", b"match"])

    def test_partial_and_similar_phrases_do_not_activate(self):
        for text in ("Hey Sky", "Hey Skype", "Skydive", "Hey Sky Drive",
                     "I think Hey Skydive is a phrase for testing"):
            with self.subTest(text=text):
                samples = self.speak(text)
                result = self.listen("Hey Skydive", samples, "high", testing=True)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(b"miss", result.stdout.splitlines())
                self.assertNotIn(b"match", result.stdout)
                self.assertNotIn(b"heard", result.stdout)

    def test_ok_skydive_rejects_similar_speech_in_both_modes(self):
        correct = self.speak("Okay Skydive")
        for trigger in ("Ok Skydive", "Okay Skydive"):
            for testing in (True, False):
                with self.subTest(trigger=trigger, testing=testing):
                    result = self.listen(trigger, correct, "high", testing=testing)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines()[-1], b"heard" if testing else b"match")
                    for words in ("Okay Skype", "Okay Sky", "Hey Skydive"):
                        wrong = self.listen(trigger, self.speak(words), "high", testing=testing)
                        self.assertEqual(wrong.returncode, 1, (words, wrong.stderr))
                        self.assertNotIn(b"match", wrong.stdout)
                        self.assertNotIn(b"heard", wrong.stdout)

    def test_custom_phrase_and_zero_input(self):
        samples = self.speak("Hello Computer")
        muted = self.listen("Hello Computer", bytes(64000), testing=True)
        self.assertEqual(muted.returncode, 1)
        self.assertEqual(set(muted.stdout.splitlines()), {b"listening", b"level 0"})
        result = self.listen("Hello Computer", samples, "medium")
        self.assertEqual(result.stdout.splitlines(), [b"listening", b"match"])
