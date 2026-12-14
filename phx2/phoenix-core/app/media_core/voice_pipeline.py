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
        # در حالت تست، اگر فایل متنی ساده باشد می‌خواند؛ در غیر این صورت متن نمونه برمی‌گرداند
        try:
            content = path.read_text(encoding="utf-8").strip()
            if content:
                return content
        except UnicodeDecodeError:
            pass
        return "سلام، برنامه تمرینی میخوام" if language == "fa" else "Hello, I want a workout plan"


class DummyTTSProvider:
    """پیاده‌سازی آزمایشی TTS برای تولید فایل خروجی صوتی در مسیر محلی."""

    def synthesize(self, text: str, output_path: str | Path, language: str = "fa") -> Path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # تولید یک فایل خروجی شبیه‌سازی‌شده برای تست مسیر و جریان کار
        header = f"[TTS:{language}] {text}\n".encode("utf-8")
        out.write_bytes(header)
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
        self.stt = stt_provider or DummySTTProvider()
        self.tts = tts_provider or DummyTTSProvider()

    def process_voice_turn(
        self,
        audio_input_path: str | Path,
        audio_output_path: str | Path | None = None,
        language: str = "fa",
    ) -> VoiceTurnOutput:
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