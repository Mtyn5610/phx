"""Bound request bodies before FastAPI parses untrusted JSON."""

from starlette.responses import JSONResponse

MAX_VAULT_BLOB_CHARS = 5 * 1024 * 1024
MAX_VAULT_REQUEST_BYTES = 6 * 1024 * 1024
MAX_OTHER_REQUEST_BYTES = 64 * 1024


class RequestBodyLimitMiddleware:
    """Limit both declared length and actual streamed body bytes.

    This API handles small JSON requests plus a separately bounded encrypted
    vault envelope. Never log or reflect the request body on rejection.
    Per-process connection/rate limits in the reverse proxy are still needed.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        limit = (MAX_VAULT_REQUEST_BYTES
                 if scope["method"] == "PUT" and scope["path"].rstrip("/").endswith("/vault/backup")
                 else MAX_OTHER_REQUEST_BYTES)

        async def reject(status):
            detail = "Request too large" if status == 413 else "Invalid request length"
            response = JSONResponse({"detail": detail}, status_code=status,
                                    headers={"Cache-Control": "no-store"})
            await response(scope, receive, send)

        lengths = [value for name, value in scope.get("headers", [])
                   if name.lower() == b"content-length"]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit():
                await reject(400)
                return
            # Strip leading zeros and avoid parsing enormous integers.
            digits = lengths[0].lstrip(b"0") or b"0"
            if len(digits) > len(str(limit)) or int(digits) > limit:
                await reject(413)
                return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                await reject(400)
                return
            chunk = message.get("body", b"")
            if len(chunk) > limit - len(body):
                await reject(413)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        if lengths and len(body) != int(digits):
            await reject(400)
            return

        payload = bytes(body)
        del body
        delivered = False

        async def replay():
            nonlocal delivered, payload
            if delivered:
                return await receive()
            delivered = True
            data, payload = payload, b""
            return {"type": "http.request", "body": data, "more_body": False}

        await self.app(scope, replay, send)
