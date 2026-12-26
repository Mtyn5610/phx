from pathlib import Path
import sys
import os

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-with-at-least-32-characters")

# Make the Phoenix Core package importable when pytest runs from this directory.
CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))


# Each test receives a new database (SQLite) or an isolated schema in a
# disposable, opt-in PostgreSQL service. Never read DATABASE_URL for this.
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema


@pytest.fixture(params=["sqlite", "postgres"], ids=["sqlite", "postgres"])
def isolated_database(request, tmp_path):
    backend = request.param
    if backend == "postgres" and os.environ.get("PHOENIX_TEST_POSTGRES") != "1":
        pytest.skip("requires the disposable PostgreSQL CI service")

    @asynccontextmanager
    async def open_database(*, empty=False):
        from app.migrate import migrate

        if backend == "sqlite":
            engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / (uuid4().hex + '.db')}")
            try:
                if not empty:
                    await migrate(engine, upgrade=True)
                yield engine
            finally:
                await engine.dispose()
            return

        # Hard-coded test-only loopback endpoint, with synthetic credentials.
        # This is deliberately separate from settings.DATABASE_URL.
        admin = create_async_engine(
            "postgresql+asyncpg://phoenix_ci:phoenix_ci@127.0.0.1:55432/phoenix_ci",
            connect_args={"timeout": 10, "command_timeout": 20},
        )
        schema = "phx_test_" + uuid4().hex
        created = False
        try:
            async with admin.begin() as conn:
                await conn.execute(CreateSchema(schema))
            created = True
            engine = admin.execution_options(schema_translate_map={None: schema})
            if not empty:
                await migrate(engine, upgrade=True)
            yield engine
        finally:
            try:
                if created:
                    async with admin.begin() as conn:
                        await conn.execute(DropSchema(schema, cascade=True))
            finally:
                await admin.dispose()

    return open_database


@pytest.fixture
def peer_database(tmp_path, monkeypatch):
    import asyncio
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from sqlalchemy.pool import NullPool
    from app.migrate import migrate

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'peer.db'}", poolclass=NullPool)
    asyncio.run(migrate(engine, upgrade=True))
    monkeypatch.setattr("app.auth_limits.AsyncSessionLocal", async_sessionmaker(engine))
