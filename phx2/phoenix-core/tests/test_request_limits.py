import asyncio
import base64
import hashlib

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.main import app
from app.request_limits import (
    MAX_OTHER_REQUEST_BYTES, MAX_VAULT_REQUEST_BYTES, RequestBodyLimitMiddleware,
)
from app.routes.vault_routes import validate_encrypted_backup


def test_oversized_requests_rejected_before_json_parsing(peer_database):
    async def scenario():
        async def chunks():
            # ASGITransport sends a chunked body, without Content-Length.
            for _ in range(3):
                yield b"private" * (MAX_OTHER_REQUEST_BYTES // 14)

        async with AsyncClient(transport=ASGITransport(app=app),
                               base_url="http://test") as client:
            response = await client.post("/auth/register",
                content=b"private-marker" * MAX_OTHER_REQUEST_BYTES)
            assert response.status_code == 413
            assert response.headers["cache-control"] == "no-store"
            assert "private-marker" not in response.text

            response = await client.post("/auth/register", content=chunks())
            assert response.status_code == 413
            assert "private" not in response.text

            response = await client.put("/vault/backup",
                content=b"x" * (MAX_VAULT_REQUEST_BYTES + 1))
            assert response.status_code == 413

            response = await client.post("/auth/register", json={"email": "invalid"})
            assert response.status_code == 422
            assert response.headers["cache-control"] == "no-store"

    asyncio.run(scenario())


def test_vault_request_budget_allows_larger_valid_body_at_middleware_boundary():
    async def scenario():
        async def echo_size(scope, receive, send):
            size = len(await Request(scope, receive).body())
            await JSONResponse({"size": size})(scope, receive, send)

        wrapped = RequestBodyLimitMiddleware(echo_size)
        async with AsyncClient(transport=ASGITransport(app=wrapped),
                               base_url="http://test") as client:
            body = b"x" * (MAX_OTHER_REQUEST_BYTES + 1)
            assert (await client.post("/auth/register", content=body)).status_code == 413
            result = await client.put("/vault/backup", content=body)
            assert result.status_code == 200 and result.json()["size"] == len(body)

    asyncio.run(scenario())


def test_content_length_rejected_without_receiving_body():
    async def scenario():
        async def fail_app(scope, receive, send):
            pytest.fail("oversized request reached downstream app")

        async def fail_receive():
            pytest.fail("oversized declared body was read")

        messages = []

        async def send(message):
            messages.append(message)

        await RequestBodyLimitMiddleware(fail_app)(
            {"type": "http", "method": "POST", "path": "/auth/register",
             "headers": [(b"content-length", str(MAX_OTHER_REQUEST_BYTES + 1).encode())]},
            fail_receive, send)
        assert messages[0]["status"] == 413

    asyncio.run(scenario())


def test_deeply_nested_encrypted_envelope_fails_closed():
    # Digest matches, but the public envelope is malformed and deeply nested.
    blob = base64.b64encode(b"[" * 2000 + b"0" + b"]" * 2000).decode()
    digest = hashlib.sha256(blob.encode()).hexdigest()
    with pytest.raises(ValueError, match="Invalid encrypted backup"):
        validate_encrypted_backup(blob, digest)
