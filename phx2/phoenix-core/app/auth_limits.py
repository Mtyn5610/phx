"""Independent committed reservations, shared across Core processes."""
import hmac
from ipaddress import ip_address, ip_network

import sqlalchemy as sa
from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from sqlalchemy.dialects import postgresql, sqlite

from app.config import settings
from app.database import AsyncSessionLocal
from app.migrate import attempts

WINDOW = 60
# peer, validated identifier
LIMITS = {"login": (30, 6), "register": (10, 3), "start": (10, 3), "finish": (20, 6)}


def peer(request):
    try:
        addr = ip_address(request.client.host)
    except (ValueError, AttributeError):
        return "unknown"
    if addr.version == 6:
        return str(addr.ipv4_mapped or ip_network(f"{addr}/64", strict=False))
    return str(addr)


async def reserve(db, action, scope, value):
    limit = LIMITS[action][0 if scope == "peer" else 1]
    key = hmac.digest(settings.JWT_SECRET_KEY.encode(),
                      f"auth-v2:{action}:{scope}:{value}".encode(), "sha256").hex()
    try:
        dialect = db.get_bind().dialect.name
        insert = {"postgresql": postgresql.insert, "sqlite": sqlite.insert}[dialect]
        now = sa.cast(sa.extract("epoch", sa.func.now()), sa.BigInteger)
        c = attempts.c
        # A fixed window never slides on rejection. Cleanup and admission
        # share a transaction, but admission does not depend on cleanup.
        await db.execute(attempts.delete().where(c.expires <= now))
        expired = c.expires <= now
        statement = insert(attempts).values(bucket=key, hits=1, expires=now + WINDOW)
        statement = statement.on_conflict_do_update(
            index_elements=[c.bucket],
            set_={"hits": sa.case((expired, 1), else_=c.hits + 1),
                  "expires": sa.case((expired, now + WINDOW), else_=c.expires)},
            where=sa.or_(expired, c.hits < limit),
        ).returning(c.hits)
        allowed = await db.scalar(statement)
        await db.commit()
    except sa.exc.SQLAlchemyError:
        raise HTTPException(503, "Authentication unavailable") from None
    if allowed is None:
        raise HTTPException(429, "Too many attempts", headers={"Retry-After": str(WINDOW)})


class AttemptRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()
        if "POST" not in self.methods:
            return handle
        action = self.path.rsplit("/", 1)[-1]

        async def limited(request: Request):
            # Before FastAPI parses JSON, even for malformed requests.
            async with AsyncSessionLocal() as db:
                await reserve(db, action, "peer", peer(request))
            return await handle(request)

        return limited
