import asyncio
import os
import subprocess
import sys
from unittest.mock import patch

import sqlalchemy as sa

from app import migrate as m
from app.database import Base
from app.models import User, PaymentTransaction, EncryptedVaultBackup, UserQuota


async def rejected(engine, upgrade=True):
    try:
        await m.migrate(engine, upgrade=upgrade)
    except m.SchemaError:
        return
    raise AssertionError("Incompatible schema accepted")


async def scenario(engine, quotas):
    await rejected(engine, False)
    tables = [User.__table__, PaymentTransaction.__table__, EncryptedVaultBackup.__table__]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        await conn.execute(User.__table__.insert().values(email="fixture@example.org", hashed_password="fake"))
        await conn.execute(PaymentTransaction.__table__.insert().values(
            user_id=1, tx_hash="fake-test", plan_type="fixture", amount_usd_equivalent=0))
        await conn.execute(EncryptedVaultBackup.__table__.insert().values(
            user_id=1, encrypted_blob="fixture", state_hash="dummy"))
        if quotas:
            await conn.run_sync(UserQuota.__table__.create)
            await conn.execute(UserQuota.__table__.insert().values(user_id=1, agent_requests_used=7))
            tables.append(UserQuota.__table__)
        before = [(await conn.execute(t.select())).all() for t in tables]
    await rejected(engine, False)
    with patch.object(m.revision, "create", side_effect=RuntimeError("interrupted")):
        try:
            await m.migrate(engine, upgrade=True)
        except RuntimeError as error:
            assert str(error) == "interrupted"
        else:
            raise AssertionError("Fault not injected")
    assert await m.migrate(engine, upgrade=True) == ("unversioned" if quotas else "legacy")
    assert await m.migrate(engine, upgrade=True) == "current"
    assert await m.migrate(engine) == "current"
    async with engine.begin() as conn:
        assert before == [(await conn.execute(t.select())).all() for t in tables]
        await conn.execute(m.revision.update().values(version=99))
    await rejected(engine)


def test_legacy(isolated_database):
    async def run():
        for quotas in (False, True):
            async with isolated_database(empty=True) as engine:
                await scenario(engine, quotas)
    asyncio.run(run())


def test_drift(isolated_database):
    async def run():
        async with isolated_database() as engine:
            async with engine.begin() as conn:
                idx = next(i for i in m.users.indexes if i.unique)
                await conn.run_sync(idx.drop)
            await rejected(engine)
            await rejected(engine, False)
    asyncio.run(run())


def test_real_command(tmp_path):
    env = dict(os.environ, DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path / 'fresh.db'}")
    for action, code in (("check", 2), ("upgrade", 0), ("check", 0), ("upgrade", 0)):
        p = subprocess.run([sys.executable, "-m", "app.migrate", action], env=env,
                           capture_output=True, timeout=15)
        assert p.returncode == code


def test_startup_check_only(isolated_database):
    from app.main import lifespan, app

    async def run():
        async with isolated_database(empty=True) as engine:
            with patch("app.main.engine", engine):
                try:
                    async with lifespan(app):
                        raise AssertionError("Unmigrated database accepted")
                except m.SchemaError:
                    pass
                assert await m.migrate(engine, upgrade=True) == "empty"
                async with lifespan(app):
                    pass
    asyncio.run(run())


def test_v1_upgrade(isolated_database):
    async def run():
        async with isolated_database(empty=True) as engine:
            async with engine.begin() as conn:
                for table in (*m.legacy, m.quota, m.revision):
                    await conn.run_sync(table.create)
                await conn.execute(m.revision.insert().values(version=1))
                await conn.execute(User.__table__.insert().values(email="sample@example.org", hashed_password="fake"))
                await conn.execute(UserQuota.__table__.insert().values(user_id=1, agent_requests_used=4))
            await rejected(engine, False)
            assert await m.migrate(engine, upgrade=True) == "v1"
            assert await m.migrate(engine, upgrade=True) == "current"
            async with engine.begin() as conn:
                assert await conn.scalar(sa.select(m.quota.c.agent_requests_used)) == 4
                assert await conn.scalar(sa.select(m.users.c.email)) == "sample@example.org"
                assert await conn.scalar(sa.select(m.revision.c.version)) == 3
    asyncio.run(run())


def test_v2_upgrade(isolated_database):
    async def run():
        async with isolated_database(empty=True) as engine:
            async with engine.begin() as conn:
                for table in (*m.legacy, m.quota, m.revision, m.attempts):
                    await conn.run_sync(table.create)
                await conn.execute(m.revision.insert().values(version=2))
                await conn.execute(User.__table__.insert().values(email="existing@example.org", hashed_password="fixture"))
                await conn.execute(m.attempts.insert().values(bucket="fixture", hits=3, expires=123))
            await rejected(engine, False)
            assert await m.migrate(engine, upgrade=True) == "v2"
            assert await m.migrate(engine, upgrade=True) == "current"
            async with engine.begin() as conn:
                assert await conn.scalar(sa.select(m.attempts.c.hits)) == 3
                assert await conn.scalar(sa.select(m.users.c.hashed_password)) == "fixture"
                assert await conn.scalar(sa.select(m.revision.c.version)) == 3
    asyncio.run(run())
