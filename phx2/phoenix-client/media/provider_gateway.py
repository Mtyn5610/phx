"""Explicit operator-hosted gateway; no built-in credentials or model selection."""
from urllib.parse import urlsplit
import httpx
from .media_pipeline import MAX_AUDIO, MAX_MEDIA


class GatewayProvider:
    """Adapt an operator-configured HTTPS service implementing PROVIDERS.md."""
    def __init__(self, base_url: str, api_key: str, transport: httpx.AsyncBaseTransport | None = None):
        u = urlsplit(base_url)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError("Provider gateway requires HTTPS")
        if not api_key:
            raise ValueError("Provider credential required")
        self.base = base_url.rstrip("/")
        self.api_key = api_key
        self.transport = transport

    async def _bytes(self, path: str, body: dict, mime: str, maximum: int) -> bytes:
        async with httpx.AsyncClient(timeout=60, transport=self.transport, trust_env=False,
                                     follow_redirects=False) as client:
            async with client.stream("POST", self.base + path, json=body,
                                     headers={"Authorization": "Bearer " + self.api_key}) as response:
                response.raise_for_status()
                if not response.headers.get("content-type", "").lower().startswith(mime):
                    raise ValueError("Unexpected provider content type")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > maximum:
                        raise ValueError("Provider result exceeds size limit")
        if not data:
            raise ValueError("Empty provider response")
        return bytes(data)

    async def generate_image(self, prompt: str, size: str = "1024x1024") -> bytes:
        return await self._bytes("/image", {"prompt": prompt, "size": size}, "image/", MAX_MEDIA)

    async def generate_video(self, prompt: str, duration_sec: int = 5) -> bytes:
        return await self._bytes("/video", {"prompt": prompt, "duration_sec": duration_sec}, "video/", MAX_MEDIA)

    async def synthesize(self, text: str, language: str = "fa", voice: str = "default") -> bytes:
        return await self._bytes("/tts", {"text": text, "language": language, "voice": voice}, "audio/", MAX_AUDIO)
