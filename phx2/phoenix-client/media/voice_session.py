import asyncio
import json
from pathlib import Path
import re
from threading import Lock
from typing import Mapping, Protocol

from .media_pipeline import MAX_AUDIO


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
        if not isinstance(audio_bytes, bytes) or not 0 < len(audio_bytes) <= MAX_AUDIO or len(audio_bytes) % 2:
            raise ValueError("Expected bounded mono PCM16 audio")
        def transcribe():
            rec = self._recognizer(self._model, 16_000)
            texts = []
            for offset in range(0, len(audio_bytes), 8000):
                if rec.AcceptWaveform(audio_bytes[offset:offset+8000]):
                    texts.append(json.loads(rec.Result()).get("text", ""))
            texts.append(json.loads(rec.FinalResult()).get("text", ""))
            return " ".join(x for x in texts if x).strip()
        return await asyncio.to_thread(transcribe)


def _language_code(language: str) -> str:
    """Accept an explicit language or language-region locale; no silent fallback."""
    if not isinstance(language, str) or not re.fullmatch(r"[a-zA-Z]{2,3}(?:[-_][a-zA-Z]{2})?", language):
        raise ValueError("Invalid speech language")
    return re.split(r"[-_]", language.casefold())[0]


class VoskLanguageRouter:
    """Route speech to separately installed local weights by declared language.

    Configured directories are trusted by the operator. Construction does not
    load any model weights, perform networking or capture audio. Use through
    MediaPipeline, which requests explicit consent before transcription.
    """
    def __init__(self, models: Mapping[str, str | Path]):
        if not models or len(models) > 16:
            raise ValueError("Configure 1 to 16 local language models")
        self._paths: dict[str, Path] = {}
        for language, path in models.items():
            code = _language_code(language)
            if code in self._paths:
                raise ValueError("Duplicate speech language")
            directory = Path(path).expanduser().resolve()
            if not directory.is_dir():
                raise FileNotFoundError("Install a trusted local speech model first")
            self._paths[code] = directory
        self._loaded: tuple[str, VoskSTT] | None = None
        self._lock = Lock()

    @property
    def configured_languages(self) -> tuple[str, ...]:
        """Configured folders, not validation of weights or inference quality."""
        return tuple(sorted(self._paths))

    def _engine(self, code: str) -> VoskSTT:
        with self._lock:
            if self._loaded is None or self._loaded[0] != code:
                self._loaded = (code, VoskSTT(self._paths[code]))
            return self._loaded[1]

    async def transcribe(self, audio_bytes: bytes, language: str = "fa") -> str:
        code = _language_code(language)
        if code not in self._paths:
            raise ValueError("No local speech model configured for this language")
        if not isinstance(audio_bytes, bytes) or not 0 < len(audio_bytes) <= MAX_AUDIO or len(audio_bytes) % 2:
            raise ValueError("Expected bounded mono PCM16 audio")
        engine = await asyncio.to_thread(self._engine, code)
        return await engine.transcribe(audio_bytes, language=code)
