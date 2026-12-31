"""Optional mailbox proof. Never queue or log the plaintext credential."""
import asyncio
from email.message import EmailMessage
import hmac
import secrets
import smtplib
import ssl

from fastapi import HTTPException
from pydantic import BaseModel, EmailStr, Field
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite

from app.auth import hash_password
from app.auth_limits import reserve
from app.config import settings
from app.migrate import challenges
from app.models import User
from app.schemas import UserRegisterRequest


class Start(BaseModel, extra="forbid"):
    email: EmailStr


class Finish(UserRegisterRequest, extra="forbid"):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)


def unavailable():
    return HTTPException(503, "Registration unavailable")


def require_sender():
    if not (settings.REQUIRE_EMAIL_VERIFICATION and settings.SIGNUP_SMTP_HOST
            and settings.SIGNUP_SMTP_HOST.strip() and settings.SIGNUP_FROM
            and settings.SIGNUP_SMTP_USER and settings.SIGNUP_SMTP_USER.strip()
            and settings.SIGNUP_SMTP_PASSWORD and settings.SIGNUP_SMTP_PASSWORD.get_secret_value()):
        raise unavailable()


def deliver(email, code):
    message = EmailMessage()
    message["From"] = settings.SIGNUP_FROM
    message["To"] = email
    message["Subject"] = "Phoenix registration"
    message.set_content(f"Registration code (10 minutes):\n{code}\n"
                        "Never share this code. Ignore if you did not request it. "
                        "Existing accounts are unchanged.")
    with smtplib.SMTP_SSL(settings.SIGNUP_SMTP_HOST, settings.SIGNUP_SMTP_PORT,
                          timeout=8, context=ssl.create_default_context()) as smtp:
        smtp.login(settings.SIGNUP_SMTP_USER, settings.SIGNUP_SMTP_PASSWORD.get_secret_value())
        if smtp.send_message(message):
            raise RuntimeError("Delivery failed")


def digest(email, code=""):
    data = f"signup-v3\0{email}\0{code}".encode()
    return hmac.digest(settings.JWT_SECRET_KEY.encode(), data, "sha256").hex()


def insert(db, table):
    driver = {"postgresql": postgresql, "sqlite": sqlite}[db.get_bind().dialect.name]
    return driver.insert(table)


def now(db):
    clock = sa.func.clock_timestamp() if db.get_bind().dialect.name == "postgresql" else sa.func.now()
    return sa.cast(sa.extract("epoch", clock), sa.BigInteger)


async def start(db, email):
    require_sender()
    await reserve(db, "start", "email", email)
    code = secrets.token_urlsafe(32)
    # Identical work for all addresses. No user lookup and no open SQL
    # transaction during delivery. Only successfully accepted mail can activate.
    try:
        await asyncio.wait_for(asyncio.to_thread(deliver, email, code), timeout=12)
    except Exception:
        raise unavailable() from None
    try:
        await db.execute(challenges.delete().where(challenges.c.expires <= now(db)))
        values = dict(proof=digest(email, code), expires=now(db)+600)
        stmt = insert(db, challenges).values(recipient=digest(email), **values)
        await db.execute(stmt.on_conflict_do_update(index_elements=[challenges.c.recipient], set_=values))
        await db.commit()
    except sa.exc.SQLAlchemyError:
        await db.rollback()
        raise unavailable() from None
    return {"status": "accepted"}


async def finish(db, body):
    require_sender()
    email = body.email.lower()
    await reserve(db, "finish", "email", email)
    password_hash = await asyncio.to_thread(hash_password, body.password)
    c = challenges.c
    try:
        # Consume and create atomically. A conflict consumes a valid code
        # without changing the existing account or issuing a login token.
        used = await db.scalar(challenges.delete().where(
            c.recipient == digest(email), c.proof == digest(email, body.code),
            c.expires > now(db)).returning(c.recipient))
        user_id = None
        if used:
            users = User.__table__
            stmt = insert(db, users).values(email=email, hashed_password=password_hash)
            user_id = await db.scalar(stmt.on_conflict_do_nothing(
                index_elements=[users.c.email]).returning(users.c.id))
        await db.commit()
    except sa.exc.SQLAlchemyError:
        await db.rollback()
        raise unavailable() from None
    if user_id is None:
        raise HTTPException(400, "Cannot complete registration")
    return user_id
