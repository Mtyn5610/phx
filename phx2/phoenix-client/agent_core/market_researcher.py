from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Any
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx


@dataclass(frozen=True)
class MarketQuote:
    coin_id: str
    usd: Decimal
    change_24h: Decimal | None
    observed_at: datetime
    source: str = "CoinGecko"


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    source: str
    published: str | None


class MarketResearcher:
    """Source-attributed observations only, never automatic trading."""
    COINGECKO_SIMPLE_PRICE = "https://api.coingecko.com/api/v3/simple/price"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None,
                 api_key: str | None = None) -> None:
        self.transport = transport
        self.api_key = api_key

    async def fetch_crypto_snapshot(self, coin_ids: list[str] | None = None) -> dict[str, Any]:
        ids = coin_ids if coin_ids is not None else ["bitcoin", "ethereum", "binancecoin"]
        if not 1 <= len(ids) <= 20 or any(not re.fullmatch(r"[a-z0-9-]{1,80}", i) for i in ids):
            raise ValueError("Invalid coin identifiers")
        ids = list(dict.fromkeys(ids))
        headers = {"x-cg-demo-api-key": self.api_key} if self.api_key else {}
        async with httpx.AsyncClient(timeout=10.0, transport=self.transport,
                                     trust_env=False, follow_redirects=False) as client:
            response = await client.get(self.COINGECKO_SIMPLE_PRICE, headers=headers,
                params={"ids": ",".join(ids), "vs_currencies": "usd",
                        "include_24hr_change": "true", "include_last_updated_at": "true"})
            response.raise_for_status()
            raw = response.json()
        if not isinstance(raw, dict):
            raise ValueError("Unexpected market response")
        # No fabricated zeros or missing coins.
        return {coin: raw[coin] for coin in ids if isinstance(raw.get(coin), dict)}

    async def quotes(self, coin_ids: list[str] | None = None) -> list[MarketQuote]:
        raw = await self.fetch_crypto_snapshot(coin_ids)
        result = []
        for coin, data in raw.items():
            try:
                price = Decimal(str(data["usd"]))
                change = Decimal(str(data["usd_24h_change"])) if data.get("usd_24h_change") is not None else None
                if not price.is_finite() or price <= 0 or (change is not None and not change.is_finite()):
                    continue
                stamp = data["last_updated_at"]
                if type(stamp) is not int or stamp <= 0:
                    continue
                observed = datetime.fromtimestamp(stamp, timezone.utc)
                if observed > datetime.now(timezone.utc):
                    continue
                result.append(MarketQuote(coin, price, change, observed))
            except (InvalidOperation, ValueError, TypeError, KeyError, OverflowError, OSError):
                continue
        return result

    @staticmethod
    def describe(quotes: list[MarketQuote], language: str = "fa") -> str:
        if not quotes:
            return "داده معتبر در دسترس نبود." if language.startswith("fa") else "No valid market data available."
        rows = [f"{q.coin_id}: USD {q.usd}; 24h: {q.change_24h if q.change_24h is not None else 'N/A'}%; "
                f"{q.source} | {q.observed_at.isoformat()}" for q in quotes]
        introduction = "مشاهدات بازار (زمان منبع؛ بدون توصیه خرید یا فروش):" if language.startswith("fa") else "Market observations (source timestamps; no trade recommendation):"
        return introduction + "\n" + "\n".join(rows)


class NewsReader:
    """Fetch only operator-configured trusted HTTPS RSS/Atom feeds."""
    MAX_BYTES = 1_000_000

    def __init__(self, sources: dict[str, str], transport: httpx.AsyncBaseTransport | None = None):
        self.sources = dict(sources)
        self.transport = transport
        for url in self.sources.values():
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Only trusted HTTPS feed URLs are allowed")

    @staticmethod
    def parse(data: bytes, source: str) -> list[NewsItem]:
        if len(data) > NewsReader.MAX_BYTES or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            raise ValueError("Unsupported or oversized news feed")
        text = data.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            raise ValueError("DTD not allowed")
        root = ElementTree.fromstring(text)
        items = []
        for node in root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry"):
            def value(tag):
                return node.findtext(tag) or node.findtext("{http://www.w3.org/2005/Atom}" + tag)
            title, link = value("title"), value("link")
            if not link:
                atom = node.find("{http://www.w3.org/2005/Atom}link")
                link = atom.get("href") if atom is not None else None
            if not title or not link or urlsplit(link).scheme != "https":
                continue
            items.append(NewsItem(" ".join(title.split())[:300], link, source,
                                  value("pubDate") or value("published") or value("updated")))
        return items[:50]

    async def fetch(self, source: str) -> list[NewsItem]:
        if source not in self.sources:
            raise ValueError("Unknown news source")
        async with httpx.AsyncClient(timeout=10, transport=self.transport, trust_env=False,
                                     follow_redirects=False) as client:
            async with client.stream("GET", self.sources[source]) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > self.MAX_BYTES:
                        raise ValueError("Oversized news feed")
        return self.parse(bytes(data), source)
