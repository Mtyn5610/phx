"""Synthetic PCM only. Never contact Windows speech services from the test suite."""
import asyncio
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import AsyncMock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "phoenix-client"))
try:
    from media import windows_voice as voice
finally:
    sys.path.pop(0)


def fixture():
    out = io.BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(b"\x01\x00" * 800)
    return out.getvalue()


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.name = voice.VOICES[0]
        self.moderator = AsyncMock()
        self.moderator.allow.return_value = True
        self.pipeline = voice.desktop_pipeline(self.name, self.moderator)

    def say(self, text=voice.SAMPLE, language="en-US", consent=True):
        return asyncio.run(self.pipeline.synthesize_voice_reply(text, language, consent=consent))

    @patch.object(voice, "_worker")
    def test_reject_before_worker(self, worker):
        for value in ("", " ", "x"*161, "<speak>test</speak>", "a\nb", "run;exit", "ab\u202e", "سلام"):
            with self.assertRaises(ValueError):
                self.say(value)
        for lang in ("en", "en-GB", "fa-IR", "fa"):
            with self.assertRaises(ValueError):
                self.say(language=lang)
        with self.assertRaises(ValueError):
            voice.desktop_pipeline("default", self.moderator)
        with self.assertRaises(PermissionError):
            self.say(consent=False)
        self.pipeline.moderator = None
        with self.assertRaises(RuntimeError):
            self.say()
        worker.assert_not_called()

    @patch.object(voice, "_worker")
    def test_integrity_and_output_gate(self, worker):
        data = fixture()
        for blob in (b"", b"incorrect", data[:-1], data[:44]+bytes(1600), bytes(voice.LIMIT+1)):
            worker.return_value = blob
            with self.assertRaises(ValueError):
                self.say()
        self.moderator.allow.assert_not_awaited()
        worker.return_value = data
        self.moderator.allow.return_value = False
        with self.assertRaises(PermissionError):
            self.say()
        self.moderator.allow.assert_awaited_once_with("audio", data)
        self.moderator.allow.return_value = True
        self.assertEqual(self.say(), data)

    @patch.object(voice, "_worker")
    def test_silent_cli(self, worker):
        worker.return_value = b"Other vendor\n"
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(voice.main([]), 0)
            with self.assertRaises(SystemExit):
                voice.main(["--smoke", self.name])
            self.assertEqual(voice.main(["--smoke", self.name, "--consent"]), 3)
            self.assertTrue(all(c.args == ({"op": "list"},) for c in worker.call_args_list))
            worker.side_effect = [self.name.encode(), fixture()]
            self.assertEqual(voice.main(["--smoke", self.name, "--consent"]), 0)
            self.assertNotIn("Other vendor", out.getvalue())
            self.assertNotIn(voice.SAMPLE, out.getvalue())
            self.assertIn("WAV verified", out.getvalue())

    def test_timeout_redaction(self):
        with patch.object(sys, "platform", "win32"), patch("ctypes.windll", create=True) as dll, \
                patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("dummy", 15)) as run:
            dll.kernel32.GetSystemDirectoryW.return_value = 1
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                voice._worker({"text": voice.SAMPLE})
            self.assertNotIn(voice.SAMPLE, str(run.call_args.args))
            self.assertFalse(run.call_args.kwargs["shell"])
            self.assertEqual(run.call_args.kwargs["timeout"], 15)
