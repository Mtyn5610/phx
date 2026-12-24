from dataclasses import dataclass
import re
import httpx


@dataclass(frozen=True)
class EducationalVideo:
    title: str
    channel: str
    url: str
    published_at: str


class EducationalVideoSearch:
    ENDPOINT = "https://www.googleapis.com/youtube/v3/search"

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None):
        if not api_key:
            raise ValueError("YouTube Data API credential required")
        self.api_key = api_key
        self.transport = transport

    async def search(self, query: str, *, consent: bool = False, limit: int = 5) -> list[EducationalVideo]:
        if consent is not True:
            raise PermissionError("Search sends the query to YouTube")
        if not 1 <= limit <= 20 or not 2 <= len(query.strip()) <= 200:
            raise ValueError("Invalid search")
        params = {"part": "snippet", "q": query, "type": "video", "videoCategoryId": "27",
                  "safeSearch": "strict", "videoEmbeddable": "true", "maxResults": str(limit),
                  "key": self.api_key}
        async with httpx.AsyncClient(timeout=15, transport=self.transport, trust_env=False,
                                     follow_redirects=False) as client:
            try:
                response = await client.get(self.ENDPOINT, params=params)
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError):
                # The upstream URL may contain the key. Never expose it in errors.
                raise RuntimeError("Educational video search failed") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError("Invalid video search response")
        items = []
        for obj in payload["items"]:
            if not isinstance(obj, dict) or not isinstance(obj.get("id"), dict) or not isinstance(obj.get("snippet"), dict):
                continue
            video_id = obj["id"].get("videoId")
            snippet = obj["snippet"]
            if not isinstance(video_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
                continue
            items.append(EducationalVideo(str(snippet.get("title", "")),
                          str(snippet.get("channelTitle", "")),
                          "https://www.youtube.com/watch?v=" + video_id,
                          str(snippet.get("publishedAt", ""))))
        return items[:limit]
