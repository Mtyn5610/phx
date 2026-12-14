from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from web3 import Web3

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import PaymentTransaction, User
from app.schemas import VerifyTokenPaymentRequest

router = APIRouter(prefix="/payments", tags=["Token Payments"])

ERC20_TRANSFER_TOPIC = Web3.keccak(text="Transfer(address,address,uint256)").hex()


@router.post("/verify-token")
async def verify_token_payment(
    body: VerifyTokenPaymentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    tx_hash = body.tx_hash.strip()
    existing = await db.execute(select(PaymentTransaction).where(PaymentTransaction.tx_hash == tx_hash))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=await get_msg("tx_already_used", lang))

    w3 = Web3(Web3.HTTPProvider(settings.RPC_URL))
    try:
        receipt = w3.eth.get_transaction_receipt(tx_hash)
    except Exception:
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    if not receipt or receipt.get("status") != 1:
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    expected_contract = settings.TOKEN_CONTRACT_ADDRESS.lower()
    expected_treasury = settings.TREASURY_WALLET_ADDRESS.lower()
    valid_transfer = False

    for log in receipt.get("logs", []):
        if log.get("address", "").lower() != expected_contract:
            continue
        topics = [t.hex() if hasattr(t, "hex") else str(t) for t in log.get("topics", [])]
        if len(topics) >= 3 and topics[0].lower() == ERC20_TRANSFER_TOPIC.lower():
            to_addr = "0x" + topics[2][-40:].lower()
            if to_addr == expected_treasury:
                valid_transfer = True
                break

    if not valid_transfer:
        raise HTTPException(status_code=400, detail=await get_msg("invalid_recipient", lang))

    days = 30 if body.plan_type == "monthly" else 365
    price_usd = settings.MONTHLY_PRICE_USD if body.plan_type == "monthly" else settings.YEARLY_PRICE_USD

    now = datetime.now(timezone.utc)
    base_time = current_user.subscription_expires_at
    if base_time and base_time.tzinfo is None:
        base_time = base_time.replace(tzinfo=timezone.utc)
    start_from = base_time if (base_time and base_time > now) else now
    current_user.subscription_expires_at = start_from + timedelta(days=days)

    tx_record = PaymentTransaction(
        user_id=current_user.id,
        tx_hash=tx_hash,
        plan_type=body.plan_type,
        amount_usd_equivalent=price_usd,
    )
    db.add(tx_record)
    await db.commit()

    return {
        "status": "ok",
        "message": await get_msg("subscription_activated", lang),
        "plan_type": body.plan_type,
        "subscription_expires_at": current_user.subscription_expires_at,
    }