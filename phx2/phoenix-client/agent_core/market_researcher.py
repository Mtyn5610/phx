from typing import Any
import httpx


class MarketResearcher:
    """دریافت داده‌های لحظه‌ای بازار رمزارز و خلاصه‌سازی تحلیلی"""

    COINGECKO_SIMPLE_PRICE = "https://api.coingecko.com/api/v3/simple/price"

    async def fetch_crypto_snapshot(self, coin_ids: list[str] | None = None) -> dict[str, Any]:
        ids = ",".join(coin_ids or ["bitcoin", "ethereum", "binancecoin"])
        params = {
            "ids": ids,
            "vs_currencies": "usd",
            "include_24hr_change": "true",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(self.COINGECKO_SIMPLE_PRICE, params=params)
            resp.raise_for_status()
            return resp.json()