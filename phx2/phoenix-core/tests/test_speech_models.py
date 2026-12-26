"""Tests routing/consent without loading real voice weights or audio."""
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client"


class SpeechModelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sys.path.insert(0, str(CLIENT))
        self.addCleanup(sys.path.remove, str(CLIENT))
        self.voice = importlib.import_module("media.voice_session")
        self.pipeline = importlib.import_module("media.media_pipeline")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fa = Path(folder.name) / "fa"
        self.en = Path(folder.name) / "en"
        self.fa.mkdir()
        self.en.mkdir()

    async def test_only_selected_model_loads_and_language_switches(self):
        with patch.object(self.voice, "VoskSTT") as loader:
            english = AsyncMock()
            english.transcribe.return_value = "hello"
            persian = AsyncMock()
            persian.transcribe.return_value = "سلام"
            loader.side_effect = [persian, english]
            router = self.voice.VoskLanguageRouter({"fa": self.fa, "en": self.en})
            self.assertEqual(router.configured_languages, ("en", "fa"))
            loader.assert_not_called()
            pipeline = self.pipeline.MediaPipeline(stt=router)
            with self.assertRaises(PermissionError):
                await pipeline.process_voice_input(b"\x00\x00", language="fa-IR")
            loader.assert_not_called()
            self.assertEqual(await pipeline.process_voice_input(
                b"\x00\x00", language="fa-IR", consent=True), "سلام")
            self.assertEqual(await pipeline.process_voice_input(
                b"\x00\x00", language="fa", consent=True), "سلام")
            loader.assert_called_once_with(self.fa.resolve())
            self.assertEqual(await pipeline.process_voice_input(
                b"\x00\x00", language="en-US", consent=True), "hello")
            self.assertEqual(loader.call_count, 2)
            loader.assert_called_with(self.en.resolve())
            english.transcribe.assert_awaited_once_with(b"\x00\x00", language="en")

    async def test_unsupported_language_and_invalid_pcm_do_not_load(self):
        with patch.object(self.voice, "VoskSTT") as loader:
            router = self.voice.VoskLanguageRouter({"fa": self.fa})
            for language in ["en", "fa/../../", ""]:
                with self.assertRaises(ValueError):
                    await router.transcribe(b"\x00\x00", language)
            for audio in [b"", b"x", b"x" * (self.pipeline.MAX_AUDIO + 2)]:
                with self.assertRaises(ValueError):
                    await router.transcribe(audio, "fa")
            loader.assert_not_called()

    async def test_missing_and_duplicate_language_directory(self):
        with self.assertRaises(FileNotFoundError):
            self.voice.VoskLanguageRouter({"fa": self.fa / "absent"})
        with self.assertRaises(ValueError):
            self.voice.VoskLanguageRouter({"fa": self.fa, "fa-IR": self.en})
        with self.assertRaises(ValueError):
            self.voice.VoskLanguageRouter({})


if __name__ == "__main__":
    unittest.main()
