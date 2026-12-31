import asyncio

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database import get_db
from app.main import app
from app.models import User


def test_registration_login_and_account_isolation(isolated_database, monkeypatch):
    async def scenario():
        async with isolated_database() as engine:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            monkeypatch.setattr("app.auth_limits.AsyncSessionLocal", sessions)

            async def override_db():
                async with sessions() as db:
                    yield db

            # ASGITransport does not run the app lifespan; all requests use the
            # fixture's isolated DB, not the configured server engine.
            previous = app.dependency_overrides.get(get_db)
            app.dependency_overrides[get_db] = override_db
            try:
                async with AsyncClient(transport=ASGITransport(app=app),
                                       base_url="http://test") as client:
                    assert (await client.get("/auth/me")).status_code == 401
                    credentials = {"email": "phoenix-test@example.com",
                                   "password": "synthetic password only"}
                    registrations = await asyncio.gather(
                        client.post("/auth/register", json=credentials),
                        client.post("/auth/register", json=credentials),
                    )
                    assert sorted(r.status_code for r in registrations) == [201, 400]
                    assert (await client.post("/auth/login", json={
                        **credentials, "password": "wrong password"})).status_code == 401
                    login = await client.post("/auth/login", json=credentials)
                    assert login.status_code == 200
                    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
                    me = await client.get("/auth/me", headers=headers)
                    assert me.status_code == 200
                    assert me.json()["email"] == credentials["email"]
                    assert me.json()["is_subscribed"] is False
                    assert me.headers["cache-control"] == "no-store"
                    other = await client.post("/auth/register", json={
                        **credentials, "email": "phoenix-other@example.com"})
                    assert other.status_code == 201
                    other_me = await client.get("/auth/me", headers={
                        "Authorization": "Bearer " + other.json()["access_token"]})
                    assert other_me.status_code == 200
                    assert other_me.json()["id"] != me.json()["id"]
                    async with sessions() as db:
                        assert await db.scalar(select(func.count()).select_from(User)) == 2
            finally:
                if previous is None:
                    app.dependency_overrides.pop(get_db, None)
                else:
                    app.dependency_overrides[get_db] = previous

    asyncio.run(scenario())
