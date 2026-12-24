import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker
from web3 import Web3

from app.config import settings
from app.models import PaymentTransaction, User
from app.routes import payment_routes
from app.schemas import VerifyTokenPaymentRequest


def test_signature_is_required():
    with pytest.raises(ValidationError):
        VerifyTokenPaymentRequest(tx_hash="0x" + "12" * 32, plan_type="monthly")


def test_claim_ownership_replay_and_concurrent_extensions(isolated_database, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_CLAIM_DOMAIN", "test.example.invalid")
    monkeypatch.setattr(settings, "MONTHLY_TOKEN_AMOUNT", "3")
    payer = Account.create()
    stranger = Account.create()

    # No test uses an RPC server or broadcasts a transaction.
    monkeypatch.setattr(payment_routes, "_verify_receipt_payment",
                        lambda w3, tx_hash, plan: (3, payer.address))

    async def scenario():
        async with isolated_database() as engine:
            sessions = async_sessionmaker(engine, expire_on_commit=False)
            initial_expiry = datetime.now(timezone.utc) + timedelta(days=5)
            async with sessions() as db:
                a = User(email="a@example.test", hashed_password="test",
                         subscription_expires_at=initial_expiry)
                b = User(email="b@example.test", hashed_password="test")
                db.add_all([a, b])
                await db.commit()
                a_id, b_id = a.id, b.id

            def signed_body(user_id, tx_hash, wallet=payer):
                message = payment_routes._claim_message(user_id, tx_hash, "monthly")
                sig = wallet.sign_message(encode_defunct(text=message)).signature
                return VerifyTokenPaymentRequest(
                    tx_hash=tx_hash, plan_type="monthly", signature=Web3.to_hex(sig)
                )

            async def submit(user_id, body):
                async with sessions() as db:
                    # Simulate authentication's read before the payment transaction.
                    user = await db.get(User, user_id)
                    try:
                        return await payment_routes.verify_token_payment(body, user, db, "en")
                    except HTTPException as exc:
                        return exc

            h1, h2 = "0x" + "12" * 32, "0x" + "34" * 32
            wrong_signer = await submit(a_id, signed_body(a_id, h1, stranger))
            assert wrong_signer.status_code == 400
            cross_account = await submit(b_id, signed_body(a_id, h1))
            assert cross_account.status_code == 400

            # Two distinct payments must both extend the same user's subscription;
            # concurrent copies of a payment may only extend it once.
            results = await asyncio.gather(
                submit(a_id, signed_body(a_id, h1)),
                submit(a_id, signed_body(a_id, h2)),
                submit(a_id, signed_body(a_id, h1)),
            )
            assert sum(isinstance(r, dict) for r in results) == 2
            rejected = [r for r in results if isinstance(r, HTTPException)]
            assert len(rejected) == 1 and rejected[0].status_code == 400

            duplicate_for_other_user = await submit(b_id, signed_body(b_id, h1))
            assert duplicate_for_other_user.status_code == 400

            async with sessions() as db:
                assert await db.scalar(select(func.count()).select_from(PaymentTransaction)) == 2
                a = await db.get(User, a_id)
                b = await db.get(User, b_id)
                assert a.subscription_expires_at.replace(tzinfo=timezone.utc) == initial_expiry + timedelta(days=60)
                assert b.subscription_expires_at is None

            # The same unused receipt claimed concurrently by different accounts
            # must commit exactly once, even though their user-row locks differ.
            h3 = "0x" + "56" * 32
            race = await asyncio.gather(
                submit(a_id, signed_body(a_id, h3)),
                submit(b_id, signed_body(b_id, h3)),
            )
            assert sum(isinstance(r, dict) for r in race) == 1
            assert sum(isinstance(r, HTTPException) and r.status_code == 400
                       for r in race) == 1
            async with sessions() as db:
                assert await db.scalar(select(func.count()).select_from(PaymentTransaction)) == 3
                receipt = (await db.execute(select(PaymentTransaction).where(
                    PaymentTransaction.tx_hash == h3))).scalar_one()
                a = await db.get(User, a_id)
                b = await db.get(User, b_id)
                if receipt.user_id == a_id:
                    assert a.subscription_expires_at.replace(tzinfo=timezone.utc) == initial_expiry + timedelta(days=90)
                    assert b.subscription_expires_at is None
                else:
                    assert receipt.user_id == b_id
                    assert a.subscription_expires_at.replace(tzinfo=timezone.utc) == initial_expiry + timedelta(days=60)
                    assert b.subscription_expires_at is not None

    asyncio.run(scenario())
