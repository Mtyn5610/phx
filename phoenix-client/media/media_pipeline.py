from dataclasses import dataclass
from typing import Protocol


class SpeechToTextProvider(Protocol):
    async def transcribe(self, audio_bytes: bytes, language: str = "fa") -> str: ...


class TextToSpeechProvider(Protocol):
    async def synthesize(self, text: str, language: str = "fa", voice: str = "default") -> bytes: ...


class ImageGeneratorProvider(Protocol):
    async def generate_image(self, prompt: str, size: str = "1024x1024") -> bytes: ...


class VideoGeneratorProvider(Protocol):
    async def generate_video(self, prompt: str, duration_sec: int = 5) -> bytes: ...


@dataclass
class MultimodalRequest:
    modality: str
    prompt_or_text: str
    language: str = "fa"
    audio_input: bytes | None = None
    image_size: str = "1024x1024"
    video_duration_sec: int = 5


@dataclass
class MultimodalResult:
    modality: str
    transcript: str | None = None
    reply_text: str | None = None
    audio_output: bytes | None = None
    media_bytes: bytes | None = None


class MediaPipeline:
    """هماهنگ‌کننده پردازش صوت، عکس و ویدئو روی کلاینت"""

    def __init__(
        self,
        stt: SpeechToTextProvider | None = None,
        tts: TextToSpeechProvider | None = None,
        image_gen: ImageGeneratorProvider | None = None,
        video_gen: VideoGeneratorProvider | None = None,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.image_gen = image_gen
        self.video_gen = video_gen

    async def process_voice_input(self, audio_bytes: bytes, language: str = "fa") -> str:
        if not self.stt:
            raise RuntimeError("سرویس تبدیل صوت به متن (STT) متصل نشده است.")
        text = await self.stt.transcribe(audio_bytes=audio_bytes, language=language)
        return text.strip()

    async def synthesize_voice_reply(self, text: str, language: str = "fa") -> bytes:
        if not self.tts:
            raise RuntimeError("سرویس تبدیل متن به صوت (TTS) متصل نشده است.")
        return await self.tts.synthesize(text=text, language=language)

    async def create_image(self, prompt: str, size: str = "1024x1024") -> bytes:
        if not self.image_gen:
            raise RuntimeError("سرویس تولید تصویر متصل نشده است.")
        return await self.image_gen.generate_image(prompt=prompt, size=size)

    async def create_video(self, prompt: str, duration_sec: int = 5) -> bytes:
        if not self.video_gen:
            raise RuntimeError("سرویس تولید ویدئو متصل نشده است.")
        return await self.video_gen.generate_video(prompt=prompt, duration_sec=duration_sec)