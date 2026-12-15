"""Offline keyword tests. None of these commands can open a microphone."""

from array import array
import ctypes
import hashlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave
import zipfile

LISTEN = Path(__file__).resolve().parents[1] / "wake/listen"
loader = SourceFileLoader("listen", str(LISTEN))
listener = module_from_spec(spec_from_loader("listen", loader))
loader.exec_module(listener)


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)
        self.enterContext(patch.object(listener, "CACHE", self.cache))
        self.connection = self.enterContext(patch.object(listener.http.client, "HTTPSConnection"))
        self.model = self.cache / listener.MODEL

    def test_missing_package_never_builds_or_downloads(self):
        with patch.object(ctypes, "CDLL", side_effect=OSError), patch.object(listener, "build") as build:
            for args in [["--stdin", "high", "Okay Skydive"], ["--prepare"]]:
                with patch.object(listener.sys, "argv", [str(LISTEN), *args]):
                    self.assertEqual(listener.main(), 20)
            build.assert_not_called()
        self.connection.assert_not_called()

    def test_missing_model_never_downloads_from_listener(self):
        with (patch.object(ctypes, "CDLL"), patch.object(listener, "build"),
              patch.object(listener.sys, "argv", [str(LISTEN), "--stdin", "low", "Hey Skydive"])):
            self.assertEqual(listener.main(), 24)
        self.connection.assert_not_called()

    def respond(self, data):
        response = io.BytesIO(data)
        response.status = 200
        self.connection.return_value.getresponse.return_value = response

    def test_verified_download_reuse_and_repair(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr(f"{listener.MODEL}/am/test", b"model")
        data = payload.getvalue()
        with patch.multiple(listener, SIZE=len(data), ARCHIVE_HASH=hashlib.sha256(data).hexdigest(),
                            MODEL_HASH=hashlib.sha256(b"am/test\0model").hexdigest()):
            self.respond(data)
            listener.prepare()
            self.assertTrue(listener.valid_model(self.model))
            listener.prepare()
            self.connection.assert_called_once()
            (self.model / "am/test").write_bytes(b"bad")
            self.respond(data)
            listener.prepare()
            self.assertEqual(self.connection.call_count, 2)
            self.assertEqual((self.model / "am/test").read_bytes(), b"model")

    def test_invalid_download_never_extracts_or_leaves_partial_files(self):
        with patch.object(listener, "SIZE", 5), patch.object(zipfile, "ZipFile") as extract:
            for data in [b"oversized", b"bad", b"wrong"]:
                self.respond(data)
                with self.assertRaises(OSError):
                    listener.prepare()
                self.assertEqual(list(self.cache.iterdir()), [self.cache / "model.lock"])
            extract.assert_not_called()


class Wake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cache = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cache.cleanup)
        cls.cache = Path(cache.name)
        cls.model = listener.CACHE / listener.MODEL
        if listener.valid_model(cls.model):
            shutil.copytree(cls.model, cls.cache / listener.CACHE.name / listener.MODEL)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.env = dict(os.environ, XDG_CACHE_HOME=str(self.cache), PULSE_SERVER=f"unix:{temp.name}/invalid")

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

    def speak(self, words, voice="kal16", attenuate=1):
        if not shutil.which("flite") or not shutil.which("pkg-config"):
            self.skipTest("Requires flite and pkgconf")
        try:
            ctypes.CDLL("libvosk.so")
        except OSError:
            self.skipTest("Requires optional vosk-api")
        if not (self.cache / listener.CACHE.name / listener.MODEL).is_dir():
            self.skipTest("Requires cached Vosk model. Run wake/listen --prepare once.")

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

    def test_first_install_default_and_similar_speech(self):
        wrong = b"".join(self.speak(text) for text in [
            "Okay, scuba dive.", "Okay, sky guide.", "Okay, skate dive.", "Okay sky day.",
            "Okay, ski dive.", "Okay Skype Dave.",
        ])
        self.assertEqual(self.listen("Okay Skydive", wrong, "high").returncode, 1)
        sample = self.speak("Okay Skydive")
        for phrase in ["Okay Skydive", "OK Sky Dive"]:
            self.assertEqual(self.listen(phrase, sample, "medium").stdout.splitlines(),
                             [b"listening", b"match"])
        self.assertEqual(self.listen("Hey Sky", self.speak("Hey Sky"), "high").returncode, 0)
