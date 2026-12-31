from typing import Any
from urllib.parse import urlsplit
import httpx


class PhoenixAPI:
    """Authenticated, explicit calls to the project's stateless HTTP API."""
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None,
                 language: str = "fa"):
        parsed = urlsplit(base_url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("Invalid server URL")
        if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote server must use HTTPS")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.language = language
        self.token: str | None = None

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None,
                       *, authenticated: bool = True) -> dict[str, Any]:
        headers = {"Accept-Language": self.language}
        if authenticated:
            if not self.token:
                raise PermissionError("Login required")
            headers["Authorization"] = "Bearer " + self.token
        async with httpx.AsyncClient(timeout=15, transport=self.transport,
                                     trust_env=False, follow_redirects=False) as client:
            response = await client.request(method, self.base_url + path, json=body, headers=headers)
            response.raise_for_status()
            obj = response.json()
        if not isinstance(obj, dict):
            raise ValueError("Unexpected API response")
        return obj

    async def begin_signup(self, email: str) -> None:
        self.token = None
        result = await self._request("POST", "/auth/signup/start", {"email": email}, authenticated=False)
        if result != {"status": "accepted"}:
            raise ValueError("Invalid signup response")

    async def complete_signup(self, email: str, code: str, password: str) -> None:
        self.token = None
        result = await self._request("POST", "/auth/signup/finish",
                                     {"email": email, "code": code, "password": password},
                                     authenticated=False)
        token = result.get("access_token")
        if not isinstance(token, str) or not token:
            raise ValueError("Invalid signup response")
        self.token = token

    async def authenticate(self, email: str, password: str, *, register: bool = False) -> None:
        self.token = None
        result = await self._request("POST", "/auth/register" if register else "/auth/login",
                                     {"email": email, "password": password}, authenticated=False)
        if not isinstance(result.get("access_token"), str) or not result["access_token"]:
            raise ValueError("Invalid authentication response")
        self.token = result["access_token"]

    async def account(self) -> dict[str, Any]:
        return await self._request("GET", "/auth/me")

    async def authorize_media(self, prompt: str, kind: str, size: str) -> bool:
        result = await self._request("POST", "/media/authorize",
                                     {"prompt": prompt, "modality": kind, "size_or_duration": size})
        return result.get("status") == "authorized" and result.get("modality") == kind

    async def claim_message(self, tx_hash: str, plan: str) -> str:
        result = await self._request("POST", "/payments/claim-message",
                                     {"tx_hash": tx_hash, "plan_type": plan})
        message = result.get("message")
        if not isinstance(message, str) or not message:
            raise ValueError("Missing claim message")
        return message

    async def verify_payment(self, tx_hash: str, plan: str, signature: str) -> dict[str, Any]:
        # Signature must be produced by the user's wallet; no key handling here.
        return await self._request("POST", "/payments/verify-token",
                                   {"tx_hash": tx_hash, "plan_type": plan, "signature": signature})

    async def download_backup(self) -> dict[str, Any]:
        return await self._request("GET", "/vault/backup")

    async def upload_backup(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PUT", "/vault/backup", payload)

    async def delete_backup(self) -> dict[str, Any]:
        return await self._request("DELETE", "/vault/backup")
