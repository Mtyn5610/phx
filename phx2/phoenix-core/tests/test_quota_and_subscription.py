import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-with-at-least-32-characters")

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import User, UserQuota
from app.quota import consume_quota


def test_is_subscribed_handles_utc_and_sqlite_naive_datetime():
    future = datetime.now(timezone.utc) + timedelta(days=1)
    expired = datetime.now(timezone.utc) - timedelta(days=1)

    assert User(subscription_expires_at=future).is_subscribed is True
    assert User(subscription_expires_at=expired).is_subscribed is False
    assert User(subscription_expires_at=future.replace(tzinfo=None)).is_subscribed is True
    assert User(subscription_expires_at=expired.replace(tzinfo=None)).is_subscribed is False
    assert User(subscription_expires_at=None).is_subscribed is False


def test_quota_is_persistent_and_stops_at_limit(isolated_database):
    async def scenario():
        async with isolated_database() as engine:
            sessions = async_sessionmaker(engine, expire_on_commit=False)

            async with sessions() as session:
                user = User(email="quota@example.test", hashed_password="not-a-real-password")
                session.add(user)
                await session.commit()
                user_id = user.id

            async def attempt():
                async with sessions() as session:
                    return await consume_quota(session, user_id, "agent", 2)

            results = await asyncio.gather(*(attempt() for _ in range(8)))
            assert sorted(value for value in results if value is not None) == [1, 2]
            assert sum(value is None for value in results) == 6

            # A new DB session sees the persisted value; media quota is independent.
            async with sessions() as session:
                quota = await session.get(UserQuota, user_id)
                assert quota is not None
                assert quota.agent_requests_used == 2
                assert quota.media_requests_used == 0
                assert await consume_quota(session, user_id, "media", 1) == 1


    asyncio.run(scenario())
