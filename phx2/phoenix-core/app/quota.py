from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UserQuota


async def consume_quota(
    db: AsyncSession,
    user_id: int,
    quota_name: str,
    limit: int,
) -> int | None:
    """
    Atomically consume one quota unit.

    Returns the new used count, or None when the limit has already been reached.
    SQLite and PostgreSQL are supported through their native INSERT .. ON CONFLICT
    statements. Other dialects fail closed rather than using a race-prone fallback.
    """
    if limit < 1:
        raise ValueError("Quota limit must be at least 1.")

    columns = {
        "agent": ("agent_requests_used", "media_requests_used"),
        "media": ("media_requests_used", "agent_requests_used"),
    }
    if quota_name not in columns:
        raise ValueError(f"Unknown quota: {quota_name}")

    counter_name, other_counter_name = columns[quota_name]
    counter = getattr(UserQuota, counter_name)
    dialect = db.get_bind().dialect.name
    values = {
        "user_id": user_id,
        counter_name: 1,
        other_counter_name: 0,
        "updated_at": datetime.now(timezone.utc),
    }

    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        raise RuntimeError(
            f"Atomic quota consumption is not implemented for database dialect: {dialect}"
        )

    statement = insert(UserQuota).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=[UserQuota.user_id],
        set_={
            counter_name: counter + 1,
            "updated_at": func.now(),
        },
        where=counter < limit,
    ).returning(counter)

    result = await db.execute(statement)
    used = result.scalar_one_or_none()
    if used is None:
        await db.rollback()
        return None

    await db.commit()
    return int(used)
