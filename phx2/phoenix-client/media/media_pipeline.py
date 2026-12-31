from dataclasses import dataclass
from typing import Protocol

MAX_AUDIO = 10 * 1024 * 1024
MAX_MEDIA = 100 * 1024 * 1024


class MediaPolicy(Protocol):
    async def authorize_media(self, prompt: str, kind: str, size: str) -> bool: ...


class OutputModerator(Protocol):
    async def allow(self, kind: str, content: bytes) -> bool: ...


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
        policy: MediaPolicy | None = None,
        moderator: OutputModerator | None = None,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.image_gen = image_gen
        self.video_gen = video_gen
        self.policy = policy
        self.moderator = moderator

    async def process_voice_input(self, audio_bytes: bytes, language: str = "fa", *, consent: bool = False) -> str:
        if consent is not True:
            raise PermissionError("Voice processing requires explicit consent")
        if not self.stt or not 0 < len(audio_bytes) <= MAX_AUDIO:
            raise RuntimeError("STT provider or valid audio input required")
        return (await self.stt.transcribe(audio_bytes=audio_bytes, language=language)).strip()

    async def synthesize_voice_reply(self, text: str, language: str = "fa", *, consent: bool = False) -> bytes:
        if consent is not True:
            raise PermissionError("Voice synthesis requires explicit consent")
        if not self.tts or self.moderator is None:
            raise RuntimeError("TTS provider and output review required")
        result = await self.tts.synthesize(text=text, language=language)
        return await self._verified_output("audio", result)

    async def _authorize(self, prompt: str, kind: str, size: str, consent: bool) -> None:
        if consent is not True:
            raise PermissionError("External processing requires explicit consent")
        if not self.policy or not self.moderator:
            raise RuntimeError("Authorization and output review providers are required")
        # Bound the exact text shared with both providers before even stripping it.
        if type(prompt) is not str or len(prompt) > 2000 or len(prompt.strip()) < 2:
            raise ValueError("Invalid media prompt")
        if await self.policy.authorize_media(prompt, kind, size) is not True:
            raise PermissionError("Media request denied")

    async def _verified_output(self, kind: str, result: bytes) -> bytes:
        limit = MAX_AUDIO if kind == "audio" else MAX_MEDIA
        if not isinstance(result, bytes) or not 0 < len(result) <= limit:
            raise ValueError("Invalid provider output")
        if self.moderator is None or await self.moderator.allow(kind, result) is not True:
            raise PermissionError("Generated output did not pass review")
        return result

    async def create_image(self, prompt: str, size: str = "1024x1024", *, consent: bool = False) -> bytes:
        if not self.image_gen:
            raise RuntimeError("Image provider not configured")
        if size not in {"512x512", "1024x1024", "1024x768", "768x1024"}:
            raise ValueError("Unsupported image size")
        await self._authorize(prompt, "image", size, consent)
        result = await self.image_gen.generate_image(prompt=prompt, size=size)
        return await self._verified_output("image", result)

    async def create_video(self, prompt: str, duration_sec: int = 5, *, consent: bool = False) -> bytes:
        if not self.video_gen:
            raise RuntimeError("Video provider not configured")
        if type(duration_sec) is not int or not 1 <= duration_sec <= 30:
            raise ValueError("Unsupported video duration")
        await self._authorize(prompt, "video", str(duration_sec), consent)
        result = await self.video_gen.generate_video(prompt=prompt, duration_sec=duration_sec)
        return await self._verified_output("video", result)
