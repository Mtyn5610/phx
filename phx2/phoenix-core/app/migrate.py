"""Explicit, additive Core migration. The revision definitions are frozen."""
import argparse
import asyncio
import os

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

schema = sa.MetaData()
C = sa.Column
timestamp = sa.DateTime(timezone=True)


def identity():
    return C("id", sa.Integer, primary_key=True, index=True)


users = sa.Table("users", schema, identity(),
    C("email", sa.String(255), nullable=False, index=True, unique=True),
    C("hashed_password", sa.String(255), nullable=False),
    C("subscription_expires_at", timestamp),
    C("created_at", timestamp, nullable=False))
vault = sa.Table("encrypted_vault_backups", schema, identity(),
    C("user_id", sa.ForeignKey("users.id"), index=True, unique=True, nullable=False),
    C("encrypted_blob", sa.Text, nullable=False),
    C("state_hash", sa.String(128), nullable=False),
    C("updated_at", timestamp, nullable=False))
payments = sa.Table("payment_transactions", schema, identity(),
    C("user_id", sa.ForeignKey("users.id"), nullable=False),
    C("tx_hash", sa.String(128), unique=True, index=True, nullable=False),
    C("plan_type", sa.String(20), nullable=False),
    C("amount_usd_equivalent", sa.Float, nullable=False),
    C("verified_at", timestamp, nullable=False))
legacy = (users, vault, payments)
quota = sa.Table("user_quotas", schema,
    C("user_id", sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    C("agent_requests_used", sa.Integer, nullable=False),
    C("media_requests_used", sa.Integer, nullable=False),
    C("updated_at", timestamp, nullable=False))
revision = sa.Table("phoenix_schema", schema, C("version", sa.Integer, primary_key=True,
                                                   autoincrement=False))
v1_names = set(schema.tables)
attempts = sa.Table("auth_attempts", schema,
    C("bucket", sa.String(64), primary_key=True),
    C("hits", sa.Integer, nullable=False),
    C("expires", sa.BigInteger, nullable=False, index=True))
v2_names = set(schema.tables)
challenges = sa.Table("signup_challenges", schema,
    C("recipient", sa.String(64), primary_key=True),
    C("proof", sa.String(64), nullable=False),
    C("expires", sa.BigInteger, nullable=False, index=True))
VERSION = 3


class SchemaError(RuntimeError):
    pass


def require(ok):
    if not ok:
        raise SchemaError("Missing or incompatible Phoenix schema. See MIGRATIONS_FA.md")


def verify_table(conn, inspector, table, namespace):
    name = table.name
    actual = inspector.get_columns(name, schema=namespace)
    require([col["name"] for col in actual] == list(table.c.keys()))
    pg = conn.dialect.name == "postgresql"
    for col, expected in zip(actual, table.c):
        kind = col["type"].compile(dialect=conn.dialect)
        wanted = expected.type.compile(dialect=conn.dialect)
        require(kind == wanted or (pg and wanted == "FLOAT" and kind == "DOUBLE PRECISION"))
        require(col["nullable"] == expected.nullable and not col.get("computed"))
        default = col.get("default")
        if pg and expected.name == "id":
            require(default and default.startswith("nextval("))
        else:
            require(default is None and not col.get("identity"))
    require(inspector.get_pk_constraint(name, schema=namespace)["constrained_columns"]
            == list(table.primary_key.columns.keys()))
    indexes = inspector.get_indexes(name, schema=namespace)
    require(all(idx.get("dialect_options", {}).get("postgresql_where") is None
                and idx.get("dialect_options", {}).get("sqlite_where") is None for idx in indexes))
    require({(i["name"], tuple(i["column_names"]), bool(i["unique"])) for i in indexes}
            == {(i.name, tuple(i.columns.keys()), bool(i.unique)) for i in table.indexes})
    require(not inspector.get_unique_constraints(name, schema=namespace))
    require(not inspector.get_check_constraints(name, schema=namespace))
    refs = inspector.get_foreign_keys(name, schema=namespace)
    require(len(refs) == len(table.foreign_keys))
    for ref in refs:
        require(ref["constrained_columns"] == ["user_id"] and ref["referred_table"] == "users"
                and ref["referred_columns"] == ["id"] and ref["referred_schema"] == namespace
                and ref["options"] == ({"ondelete": "CASCADE"} if table is quota else {}))


def inspect_state(conn):
    inspector = sa.inspect(conn)
    namespace = (conn.get_execution_options().get("schema_translate_map") or {}).get(None)
    names = set(inspector.get_table_names(schema=namespace))
    require(not inspector.get_view_names(schema=namespace))
    if not names:
        return "empty"
    require(names in ({t.name for t in legacy}, {t.name for t in (*legacy, quota)}, v1_names, v2_names, set(schema.tables)))
    for table in schema.tables.values():
        if table.name in names:
            verify_table(conn, inspector, table, namespace)
    if revision.name in names:
        versions = conn.execute(sa.select(revision.c.version)).scalars().all()
        if names == v1_names:
            require(versions == [1])
            return "v1"
        if names == v2_names:
            require(versions == [2])
            return "v2"
        require(versions == [VERSION])
        return "current"
    return "unversioned" if quota.name in names else "legacy"


def apply(conn, upgrade):
    state = inspect_state(conn)
    if not upgrade:
        require(state == "current")
        return state
    if state == "empty":
        for table in legacy:
            table.create(conn)
    else:
        for table in (vault, payments, quota):
            if table is quota and state == "legacy":
                continue
            orphan = table.outerjoin(users, table.c.user_id == users.c.id)
            require(conn.execute(sa.select(table.c.user_id).select_from(orphan)
                                 .where(users.c.id.is_(None)).limit(1)).first() is None)
    if state in ("current", "v1", "v2", "unversioned"):
        invalid = sa.or_(quota.c.agent_requests_used < 0, quota.c.media_requests_used < 0)
        require(conn.execute(sa.select(quota.c.user_id).where(invalid).limit(1)).first() is None)
    if state in ("empty", "legacy"):
        quota.create(conn)
    if state not in ("current", "v2"):
        attempts.create(conn)
    if state != "current":
        challenges.create(conn)
    if state in ("v1", "v2"):
        conn.execute(revision.update().values(version=VERSION))
    elif state != "current":
        revision.create(conn)
        conn.execute(revision.insert().values(version=VERSION))
    require(inspect_state(conn) == "current")
    return state


async def migrate(engine, *, upgrade=False):
    async with engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            # sqlite3 legacy transaction mode otherwise commits DDL separately.
            await conn.exec_driver_sql("BEGIN IMMEDIATE" if upgrade else "BEGIN")
        elif conn.dialect.name == "postgresql":
            if upgrade:
                await conn.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
                await conn.exec_driver_sql("SELECT pg_advisory_xact_lock(70681001)")
        else:
            raise SchemaError("Unsupported database")
        return await conn.run_sync(apply, upgrade)


async def cli(url, upgrade):
    engine = create_async_engine(url, hide_parameters=True)
    try:
        state = await migrate(engine, upgrade=upgrade)
        print(f"Phoenix schema v{VERSION} (previous: {state})")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "upgrade"))
    args = parser.parse_args()
    if not os.environ.get("DATABASE_URL"):
        parser.error("Explicit DATABASE_URL required")
    try:
        asyncio.run(cli(os.environ["DATABASE_URL"], args.action == "upgrade"))
    except Exception:
        parser.exit(2, "Schema check or migration failed. See MIGRATIONS_FA.md\n")
