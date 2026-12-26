from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from app.agent_core.agent_session import PhoenixClientAgent, AgentTurnResult


@runtime_checkable
class BaseSTTProvider(Protocol):
    """رابط استاندارد تبدیل صوت به متن (Speech-to-Text)."""

    def transcribe(self, audio_path: str | Path, language: str = "fa") -> str:
        ...


@runtime_checkable
class BaseTTSProvider(Protocol):
    """رابط استاندارد تبدیل متن به صوت (Text-to-Speech)."""

    def synthesize(self, text: str, output_path: str | Path, language: str = "fa") -> Path:
        ...


class DummySTTProvider:
    """پیاده‌سازی آزمایشی STT برای تست سریع خط لوله بدون نیاز به مدل خارجی."""

    def transcribe(self, audio_path: str | Path, language: str = "fa") -> str:
        path = Path(audio_path)
        if not path.exists():
            raise FileNotFoundError(f"فایل صوتی یافت نشد: {path}")
        # A simulation accepts a deliberate text fixture, never invented speech.
        if path.suffix != ".fixture":
            raise ValueError("Dummy STT accepts a .fixture file only")
        return path.read_text(encoding="utf-8").strip()


class DummyTTSProvider:
    """پیاده‌سازی آزمایشی TTS برای تولید فایل خروجی صوتی در مسیر محلی."""

    def synthesize(self, text: str, output_path: str | Path, language: str = "fa") -> Path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.suffix != ".fixture" or out.exists() or out.is_symlink():
            raise ValueError("Dummy TTS requires a new .fixture path")
        out.write_bytes(b"PHOENIX_TEST_FIXTURE_NOT_AUDIO\n")
        return out


@dataclass
class VoiceTurnOutput:
    transcript: str
    agent_result: AgentTurnResult
    audio_response_path: Path | None = None


class VoiceInteractionPipeline:
    """
    اتصال خط لوله صوتی (STT -> PhoenixClientAgent -> TTS) به حافظه محلی رمزنگاری‌شده.
    """

    def __init__(
        self,
        agent: PhoenixClientAgent,
        stt_provider: BaseSTTProvider | None = None,
        tts_provider: BaseTTSProvider | None = None,
    ) -> None:
        self.agent = agent
        self.stt = stt_provider
        self.tts = tts_provider

    def process_voice_turn(
        self,
        audio_input_path: str | Path,
        audio_output_path: str | Path | None = None,
        language: str = "fa",
        *,
        consent: bool = False,
        simulation: bool = False,
    ) -> VoiceTurnOutput:
        if consent is not True:
            raise PermissionError("Explicit voice processing consent required")
        if self.stt is None:
            raise RuntimeError("No speech-to-text provider configured")
        if audio_output_path is not None and self.tts is None:
            raise RuntimeError("No text-to-speech provider configured")
        uses_dummy = isinstance(self.stt, DummySTTProvider) or isinstance(self.tts, DummyTTSProvider)
        if uses_dummy != simulation:
            raise PermissionError("Dummy voice providers are test-only")
        if simulation and (not isinstance(self.stt, DummySTTProvider)
                           or (audio_output_path is not None and not isinstance(self.tts, DummyTTSProvider))):
            raise PermissionError("Do not mix test and real voice providers")
        transcript = self.stt.transcribe(audio_input_path, language=language).strip()
        if not transcript:
            raise ValueError("متنی از فایل صوتی استخراج نشد.")

        turn_result = self.agent.handle_turn(transcript)

        out_path: Path | None = None
        if audio_output_path is not None:
            out_path = self.tts.synthesize(
                turn_result.response_text,
                output_path=audio_output_path,
                language=language,
            )

        return VoiceTurnOutput(
            transcript=transcript,
            agent_result=turn_result,
            audio_response_path=out_path,
        )