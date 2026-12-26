import asyncio
from unittest.mock import patch

import sqlalchemy as sa
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth_limits import reserve
from app.database import get_db
from app.main import app
from app.migrate import attempts


def test_independent_worker_pools(isolated_database):
    async def run():
        async with isolated_database() as engine:
            other = create_async_engine(engine.url, execution_options=dict(engine.sync_engine.get_execution_options()))
            pools = [async_sessionmaker(e) for e in (engine, other)]

            async def attempt(i):
                async with pools[i % 2]() as db:
                    try:
                        await reserve(db, "login", "email", "sample@example.org")
                        return 200
                    except HTTPException as exc:
                        return exc.status_code

            try:
                codes = await asyncio.gather(*(attempt(i) for i in range(16)))
                assert sorted(codes) == [200]*6 + [429]*10
                async with engine.begin() as conn:
                    row = (await conn.execute(attempts.select())).one()
                    assert row.hits == 6 and len(row.bucket) == 64 and "@" not in row.bucket
                    await conn.execute(attempts.update().values(expires=0))
                assert await attempt(1) == 200
                async with engine.begin() as conn:
                    assert await conn.scalar(sa.select(attempts.c.hits)) == 1
            finally:
                await other.dispose()
    asyncio.run(run())


def test_auth_routes(isolated_database, monkeypatch):
    async def run():
        async with isolated_database() as engine:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            monkeypatch.setattr("app.auth_limits.AsyncSessionLocal", sessions)

            async def override():
                async with sessions() as db:
                    yield db

            monkeypatch.setitem(app.dependency_overrides, get_db, override)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                for i in range(11):
                    response = await client.post("/auth/register", content=b"{",
                        headers={"X-Forwarded-For": f"192.0.2.{i}", "Content-Type": "application/json"})
                    assert response.status_code == (422 if i < 10 else 429)
                assert response.headers["retry-after"] == "60"
                async with engine.begin() as conn:
                    await conn.execute(attempts.update().values(expires=0))
                body = {"email": "Example@example.org", "password": "synthetic-pass"}
                assert (await client.post("/auth/register", json=body)).status_code == 201
                async with engine.begin() as conn:
                    assert not await conn.scalar(sa.select(attempts.c.bucket).where(attempts.c.expires == 0))
                with patch("app.routes.auth_routes.verify_password", return_value=False) as verify:
                    for i in range(7):
                        email = body["email"].upper() if i % 2 else body["email"]
                        r = await client.post("/auth/login", json=dict(body, email=email))
                        assert r.status_code == (401 if i < 6 else 429)
                        if i == 0:
                            detail = r.json()
                    assert verify.call_count == 6
                    missing = await client.post("/auth/login", json=dict(body, email="missing@example.org"))
                    assert missing.status_code == 401 and missing.json() == detail
                async with engine.begin() as conn:
                    await conn.run_sync(attempts.drop)
                assert (await client.post("/auth/login", json=body)).status_code == 503
    asyncio.run(run())
