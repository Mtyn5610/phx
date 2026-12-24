import json
from pathlib import Path
import re
from typing import Protocol


class WakeWordDetector(Protocol):
    def detected(self, pcm16: bytes) -> bool: ...
    def reset(self) -> None: ...


class VoskWakeWordDetector:
    """Optional offline detector using an operator-installed local Vosk model."""
    def __init__(self, model_path: str | Path, sample_rate: int = 16_000):
        if not Path(model_path).is_dir():
            raise FileNotFoundError("Install a trusted local speech model first")
        try:
            from vosk import Model, KaldiRecognizer
        except ImportError as exc:
            raise RuntimeError("Optional Vosk package not installed") from exc
        self.model = Model(str(model_path))
        self.recognizer = KaldiRecognizer(self.model, sample_rate)

    def detected(self, pcm16: bytes) -> bool:
        if not self.recognizer.AcceptWaveform(pcm16):
            return False
        obj = json.loads(self.recognizer.Result())
        words = re.findall(r"\w+", obj.get("text", "").casefold())
        return any(word in {"phoenix", "فونیکس"} for word in words)

    def reset(self) -> None:
        self.recognizer.Reset()


class VoiceWakeGate:
    """Device adapter must obtain OS microphone permission before feeding frames.

    Never starts the microphone itself, transmits audio or saves raw audio.
    A detected wake word opens one user-approved turn, then disarms.
    """
    def __init__(self, detector: WakeWordDetector):
        self.detector = detector
        self.armed = False

    def arm(self, *, microphone_consent: bool = False) -> None:
        if microphone_consent is not True:
            raise PermissionError("Microphone consent required")
        self.detector.reset()
        self.armed = True

    def feed(self, pcm16: bytes) -> bool:
        if not self.armed:
            return False
        if not pcm16 or len(pcm16) > 320_000 or len(pcm16) % 2:
            raise ValueError("Expected bounded mono PCM16 audio frames")
        if self.detector.detected(pcm16):
            self.disarm()
            return True
        return False

    def disarm(self) -> None:
        self.armed = False
        self.detector.reset()


class VoskSTT:
    """Offline 16 kHz mono PCM16 speech transcription, no microphone capture."""
    def __init__(self, model_path: str | Path):
        if not Path(model_path).is_dir():
            raise FileNotFoundError("Install a local speech model first")
        try:
            from vosk import Model, KaldiRecognizer
        except ImportError as exc:
            raise RuntimeError("Optional Vosk package not installed") from exc
        self._model = Model(str(model_path))
        self._recognizer = KaldiRecognizer

    async def transcribe(self, audio_bytes: bytes, language: str = "fa") -> str:
        import asyncio
        def transcribe():
            if not audio_bytes or len(audio_bytes) % 2:
                raise ValueError("Expected PCM16 audio")
            rec = self._recognizer(self._model, 16_000)
            texts = []
            for offset in range(0, len(audio_bytes), 8000):
                if rec.AcceptWaveform(audio_bytes[offset:offset+8000]):
                    texts.append(json.loads(rec.Result()).get("text", ""))
            texts.append(json.loads(rec.FinalResult()).get("text", ""))
            return " ".join(x for x in texts if x).strip()
        return await asyncio.to_thread(transcribe)
