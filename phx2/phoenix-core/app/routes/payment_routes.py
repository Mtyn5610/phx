from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from web3 import Web3

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import PaymentTransaction, User
from app.schemas import VerifyTokenPaymentRequest

router = APIRouter(prefix="/payments", tags=["Token Payments"])

ERC20_ABI = [
    {
        "constant": True,
        "inputs": [],
        "name": "decimals",
        "outputs": [{"name": "", "type": "uint8"}],
        "type": "function",
    }
]
ERC20_TRANSFER_TOPIC = Web3.keccak(text="Transfer(address,address,uint256)").hex()


def _to_hex(value) -> str:
    return Web3.to_hex(value).lower()


def _expected_token_units(amount: str, decimals: int) -> int:
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid configured token amount")
    if not value.is_finite() or value <= 0:
        raise ValueError("Configured token amount must be positive")
    scaled = value * (Decimal(10) ** decimals)
    if scaled != scaled.to_integral_value():
        raise ValueError("Configured token amount has too many decimal places")
    return int(scaled)


def _verify_receipt_payment(w3: Web3, tx_hash: str, plan_type: str) -> tuple[int, str]:
    """Return exact token base units and sender after strict on-chain checks."""
    amount_config = (
        settings.MONTHLY_TOKEN_AMOUNT if plan_type == "monthly"
        else settings.YEARLY_TOKEN_AMOUNT
    )
    if amount_config is None:
        raise ValueError("Token amount is not configured")

    if not Web3.is_hex(tx_hash) or len(tx_hash) != 66:
        raise ValueError("Invalid transaction hash")

    contract_address = Web3.to_checksum_address(settings.TOKEN_CONTRACT_ADDRESS)
    treasury_address = Web3.to_checksum_address(settings.TREASURY_WALLET_ADDRESS)
    receipt = w3.eth.get_transaction_receipt(tx_hash)
    if not receipt or receipt.get("status") != 1:
        raise ValueError("Transaction failed or receipt missing")

    tx = w3.eth.get_transaction(tx_hash)
    if int(tx.get("chainId", -1)) != settings.EXPECTED_CHAIN_ID:
        raise ValueError("Unexpected chain")
    if receipt.get("to") is not None and receipt.get("to").lower() != contract_address.lower():
        # Direct ERC-20 transfer calls must target the configured token contract.
        raise ValueError("Transaction did not call configured token contract")
    latest_block = w3.eth.block_number
    confirmations = latest_block - int(receipt["blockNumber"]) + 1
    if confirmations < settings.REQUIRED_PAYMENT_CONFIRMATIONS:
        raise ValueError("Transaction is not sufficiently confirmed")

    token = w3.eth.contract(address=contract_address, abi=ERC20_ABI)
    decimals = int(token.functions.decimals().call())
    if not 0 <= decimals <= 36:
        raise ValueError("Invalid token decimals")
    expected_units = _expected_token_units(amount_config, decimals)

    tx_sender = Web3.to_checksum_address(tx["from"])
    total_units = 0
    matching_senders = set()
    for log in receipt.get("logs", []):
        if log.get("address", "").lower() != contract_address.lower():
            continue
        topics = log.get("topics", [])
        if len(topics) != 3 or _to_hex(topics[0]) != ERC20_TRANSFER_TOPIC.lower():
            continue
        sender = Web3.to_checksum_address("0x" + _to_hex(topics[1])[-40:])
        recipient = Web3.to_checksum_address("0x" + _to_hex(topics[2])[-40:])
        if recipient == treasury_address and sender == tx_sender:
            total_units += int(log["data"], 16) if isinstance(log["data"], str) else int.from_bytes(log["data"], "big")
            matching_senders.add(sender)

    if total_units != expected_units:
        raise ValueError("Transferred token amount does not match the selected plan")
    if matching_senders != {tx_sender}:
        raise ValueError("Transfer sender does not match transaction sender")

    return total_units, tx_sender


@router.post("/verify-token")
async def verify_token_payment(
    body: VerifyTokenPaymentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    tx_hash = body.tx_hash.strip().lower()
    if not Web3.is_hex(tx_hash) or len(tx_hash) != 66:
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    existing = await db.execute(select(PaymentTransaction).where(PaymentTransaction.tx_hash == tx_hash))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=await get_msg("tx_already_used", lang))

    if not settings.MONTHLY_TOKEN_AMOUNT or not settings.YEARLY_TOKEN_AMOUNT:
        raise HTTPException(status_code=503, detail="Token payment amounts are not configured")

    w3 = Web3(Web3.HTTPProvider(settings.RPC_URL, request_kwargs={"timeout": 12}))
    try:
        await asyncio.to_thread(_verify_receipt_payment, w3, tx_hash, body.plan_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    days = 30 if body.plan_type == "monthly" else 365
    price_usd = settings.MONTHLY_PRICE_USD if body.plan_type == "monthly" else settings.YEARLY_PRICE_USD

    now = datetime.now(timezone.utc)
    base_time = current_user.subscription_expires_at
    if base_time and base_time.tzinfo is None:
        base_time = base_time.replace(tzinfo=timezone.utc)
    elif base_time:
        base_time = base_time.astimezone(timezone.utc)
    start_from = base_time if (base_time and base_time > now) else now
    current_user.subscription_expires_at = start_from + timedelta(days=days)

    db.add(PaymentTransaction(
        user_id=current_user.id,
        tx_hash=tx_hash,
        plan_type=body.plan_type,
        amount_usd_equivalent=price_usd,
    ))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail=await get_msg("tx_already_used", lang))

    return {
        "status": "ok",
        "message": await get_msg("subscription_activated", lang),
        "plan_type": body.plan_type,
        "subscription_expires_at": current_user.subscription_expires_at,
    }
