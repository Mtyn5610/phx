import asyncio
from pathlib import Path

import httpx
from pydantic import SecretStr
import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import signup
from app.config import settings
from app.database import get_db
from app.main import app
from app.migrate import challenges
from app.models import User


def test_mailbox_proof(isolated_database, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/"phoenix-client"))
    from api_client import PhoenixAPI

    sent = []
    def send(email, code):
        sent.append((email, code))

    monkeypatch.setattr(signup, "deliver", send)
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    monkeypatch.setattr(settings, "SIGNUP_SMTP_HOST", None)
    monkeypatch.setattr(settings, "SIGNUP_SMTP_USER", "fixture")
    monkeypatch.setattr(settings, "SIGNUP_SMTP_PASSWORD", SecretStr("fake"))
    monkeypatch.setattr(settings, "SIGNUP_FROM", "fixture@example.org")

    async def run():
        async with isolated_database() as engine:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            async def override():
                async with sessions() as db:
                    yield db
            monkeypatch.setattr("app.auth_limits.AsyncSessionLocal", sessions)
            monkeypatch.setitem(app.dependency_overrides, get_db, override)
            transport = httpx.ASGITransport(app=app)
            client = PhoenixAPI("https://test", transport)
            email = "test@example.org"
            password = "synthetic pass"
            start, finish = "/auth/signup/start", "/auth/signup/finish"
            credentials = dict(email=email, password=password)
            async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
                assert (await http.post("/auth/register", json=credentials)).status_code == 403
                assert (await http.post(start, json=dict(email=email))).status_code == 503
                assert not sent
                monkeypatch.setattr(settings, "SIGNUP_SMTP_HOST", "smtp.invalid")
                await client.begin_signup(email.upper())
                assert client.token is None
                assert (await http.post("/auth/login", json=credentials)).status_code == 401
                first = sent[-1][1]
                async with engine.begin() as conn:
                    row = (await conn.execute(challenges.select())).one()
                    assert all(t not in str(row) for t in (email, password, first))
                    assert row.proof == signup.digest(email, first)
                await client.begin_signup(email)
                code = sent[-1][1]
                assert code != first
                bad = await http.post(finish, json=dict(credentials, code=first))
                assert bad.status_code == 400
                assert (await http.post(finish, json=dict(credentials, email="other@example.org",
                                                         code=code))).json() == bad.json()
                await client.complete_signup(email, code, password)
                assert (await client.account())["email"] == email
                replay = await http.post(finish, json=dict(credentials, code=code))
                assert replay.status_code == 400 and replay.json() == bad.json()
                existing = await http.post(start, json=dict(email=email))
                duplicate = await http.post(finish, json=dict(credentials, password="new password",
                                                              code=sent[-1][1]))
                assert duplicate.status_code == 400 and duplicate.json() == bad.json()
                await client.authenticate(email, password)
                assert (await http.post(start, json=dict(email=email.upper()))).status_code == 429

                other = "race@example.org"
                fresh = await http.post(start, json=dict(email=other))
                assert fresh.status_code == existing.status_code == 202
                assert fresh.json() == existing.json() == {"status": "accepted"}
                assert fresh.headers["cache-control"] == "no-store"
                payload = dict(email=other, code=sent[-1][1], password=password)
                async with engine.begin() as conn:
                    await conn.execute(challenges.update().values(expires=0))
                expired = await http.post(finish, json=payload)
                assert expired.status_code == 400 and expired.json() == bad.json()
                await client.begin_signup(other)
                payload["code"] = sent[-1][1]
                responses = await asyncio.gather(*(http.post(finish, json=payload) for _ in range(3)))
                assert sorted(r.status_code for r in responses) == [201,400,400]
                for _ in range(2):
                    assert (await http.post(finish, json=payload)).status_code == 400
                assert (await http.post(finish, json=payload)).status_code == 429

                def fail(address, secret):
                    raise RuntimeError("private "+secret)
                monkeypatch.setattr(signup, "deliver", fail)
                failure = await http.post(start, json=dict(email="failure@example.org"))
                assert failure.status_code == 503 and "private" not in failure.text
                async with engine.begin() as conn:
                    assert await conn.scalar(sa.select(sa.func.count()).select_from(challenges)) == 0
                    assert await conn.scalar(sa.select(sa.func.count()).select_from(User)) == 2
                monkeypatch.setattr(signup, "deliver", send)
                await client.begin_signup("failure@example.org")
                monkeypatch.setattr(settings, "SIGNUP_SMTP_HOST", None)
                with pytest.raises(httpx.HTTPStatusError) as error:
                    await client.complete_signup("failure@example.org", sent[-1][1], password)
                assert error.value.response.status_code == 503 and client.token is None
    asyncio.run(run())


def test_smtp_adapter_without_network(monkeypatch):
    import ssl
    from unittest.mock import MagicMock

    smtp = MagicMock()
    monkeypatch.setattr(signup.smtplib, "SMTP_SSL", smtp)
    monkeypatch.setattr(settings, "SIGNUP_SMTP_HOST", "smtp.invalid")
    monkeypatch.setattr(settings, "SIGNUP_FROM", "fixture@example.org")
    monkeypatch.setattr(settings, "SIGNUP_SMTP_USER", "fixture")
    monkeypatch.setattr(settings, "SIGNUP_SMTP_PASSWORD", SecretStr("fake"))
    connection = smtp.return_value.__enter__.return_value
    connection.send_message.return_value = {}
    signup.deliver("test@example.org", "synthetic-code")
    context = smtp.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    connection.login.assert_called_once_with("fixture", "fake")
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "test@example.org"
    assert "synthetic-code" in message.get_content()
    connection.send_message.return_value = {"test@example.org": (550, "refused")}
    with pytest.raises(RuntimeError):
        signup.deliver("test@example.org", "synthetic-code")
