from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import asyncio
import re

from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

from app.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import PaymentTransaction, User
from app.schemas import TokenPaymentClaimRequest, VerifyTokenPaymentRequest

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
ERC20_TRANSFER_TOPIC = Web3.to_hex(
    Web3.keccak(text="Transfer(address,address,uint256)")
).lower()
TX_HASH_PATTERN = re.compile(r"^0x[0-9a-fA-F]{64}$")


def _to_hex(value, size: int = 32) -> str:
    if isinstance(value, str):
        result = value.lower()
    elif isinstance(value, bytes):
        result = "0x" + value.hex()
    else:
        raise ValueError("Invalid blockchain hex value")
    if not re.fullmatch(r"0x[0-9a-f]{" + str(size * 2) + "}", result):
        raise ValueError("Invalid blockchain hex value")
    return result


def _is_valid_tx_hash(tx_hash: str) -> bool:
    return isinstance(tx_hash, str) and TX_HASH_PATTERN.fullmatch(tx_hash) is not None


def _parse_chain_id(value) -> int:
    """Accept Web3's integer chain id and explicit decimal/hex strings."""
    try:
        if type(value) is int:
            parsed = value
        elif isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]+|[0-9]+", value):
            parsed = int(value, 16) if value.lower().startswith("0x") else int(value)
        else:
            raise ValueError
        if parsed <= 0:
            raise ValueError
        return parsed
    except (TypeError, ValueError):
        raise ValueError("Transaction has no valid chain id")


def _configured_token_amount(plan_type: str) -> str:
    if plan_type == "monthly":
        amount = settings.MONTHLY_TOKEN_AMOUNT
    elif plan_type == "yearly":
        amount = settings.YEARLY_TOKEN_AMOUNT
    else:
        raise ValueError("Unsupported subscription plan")
    if amount is None or not str(amount).strip():
        raise ValueError(f"{plan_type.capitalize()} token amount is not configured")
    return str(amount).strip()


def _expected_token_units(amount: str, decimals: int) -> int:
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid configured token amount")
    if not value.is_finite() or value <= 0:
        raise ValueError("Configured token amount must be positive")
    if type(decimals) is not int or not 0 <= decimals <= 36:
        raise ValueError("Invalid token decimals")

    # Work with the coefficient and exponent rather than Decimal multiplication,
    # whose active context can silently round large amounts to 28 digits.
    _, digits, exponent = value.as_tuple()
    shift = exponent + decimals
    if shift < 0:
        removed = -shift
        if removed >= len(digits) or any(digits[-removed:]):
            raise ValueError("Configured token amount has too many decimal places")
        digits = digits[:-removed]
        shift = 0
    if len(digits) + shift > 78:
        raise ValueError("Configured token amount exceeds uint256")
    units = int("".join(map(str, digits))) * 10 ** shift
    if not 0 < units < 2 ** 256:
        raise ValueError("Configured token amount exceeds uint256")
    return units


def _verify_receipt_payment(w3: Web3, tx_hash: str, plan_type: str) -> tuple[int, str]:
    """Return exact token base units and sender after strict on-chain checks."""
    amount_config = _configured_token_amount(plan_type)

    if not _is_valid_tx_hash(tx_hash):
        raise ValueError("Invalid transaction hash")

    contract_address = Web3.to_checksum_address(settings.TOKEN_CONTRACT_ADDRESS)
    treasury_address = Web3.to_checksum_address(settings.TREASURY_WALLET_ADDRESS)
    if _parse_chain_id(w3.eth.chain_id) != settings.EXPECTED_CHAIN_ID:
        raise ValueError("Unexpected RPC chain")
    receipt = w3.eth.get_transaction_receipt(tx_hash)
    if not receipt or receipt.get("status") != 1:
        raise ValueError("Transaction failed or receipt missing")

    tx = w3.eth.get_transaction(tx_hash)
    if (_to_hex(tx.get("hash")) != tx_hash.lower()
            or _to_hex(receipt.get("transactionHash")) != tx_hash.lower()):
        raise ValueError("Transaction and receipt hash mismatch")
    if _parse_chain_id(tx.get("chainId")) != settings.EXPECTED_CHAIN_ID:
        raise ValueError("Unexpected chain")
    tx_to = tx.get("to")
    if not tx_to or tx_to.lower() != contract_address.lower():
        # Only direct calls to the configured ERC-20 contract are accepted.
        raise ValueError("Transaction did not call configured token contract")

    receipt_block = receipt["blockNumber"]
    latest_block = w3.eth.block_number
    if type(receipt_block) is not int or type(latest_block) is not int:
        raise ValueError("Invalid block number")
    block_hash = _to_hex(receipt.get("blockHash"))
    if tx.get("blockNumber") != receipt_block or _to_hex(tx.get("blockHash")) != block_hash:
        raise ValueError("Transaction and receipt block mismatch")
    confirmations = latest_block - receipt_block + 1
    if receipt_block < 0 or confirmations < settings.REQUIRED_PAYMENT_CONFIRMATIONS:
        raise ValueError("Transaction is not sufficiently confirmed")

    if _to_hex(w3.eth.get_block(receipt_block)["hash"]) != block_hash:
        raise ValueError("Transaction block is no longer canonical")

    token = w3.eth.contract(address=contract_address, abi=ERC20_ABI)
    decimals = token.functions.decimals().call()
    expected_units = _expected_token_units(amount_config, decimals)

    tx_sender = Web3.to_checksum_address(tx["from"])
    total_units = 0
    matching_senders = set()
    for log in receipt.get("logs", []):
        if log.get("address", "").lower() != contract_address.lower():
            continue
        topics = log.get("topics", [])
        if len(topics) != 3 or _to_hex(topics[0]) != ERC20_TRANSFER_TOPIC:
            continue
        if log.get("removed", False):
            raise ValueError("Removed token transfer log")
        sender_topic, recipient_topic = _to_hex(topics[1]), _to_hex(topics[2])
        if sender_topic[2:26] != "0" * 24 or recipient_topic[2:26] != "0" * 24:
            raise ValueError("Invalid transfer address topic")
        sender = Web3.to_checksum_address("0x" + sender_topic[-40:])
        recipient = Web3.to_checksum_address("0x" + recipient_topic[-40:])
        if recipient == treasury_address and sender == tx_sender:
            total_units += int(_to_hex(log["data"]), 16)
            matching_senders.add(sender)

    if total_units != expected_units:
        raise ValueError("Transferred token amount does not match the selected plan")
    if matching_senders != {tx_sender}:
        raise ValueError("Transfer sender does not match transaction sender")

    return total_units, tx_sender


def _claim_message(user_id: int, tx_hash: str, plan_type: str) -> str:
    if not _is_valid_tx_hash(tx_hash):
        raise ValueError("Invalid transaction hash")
    if plan_type not in {"monthly", "yearly"}:
        raise ValueError("Unsupported subscription plan")
    domain = settings.PAYMENT_CLAIM_DOMAIN
    if not domain:
        raise ValueError("Payment claim domain is not configured")
    return (
        "Phoenix subscription claim v1\n"
        f"Domain: {domain}\n"
        f"Account: {user_id}\n"
        f"Chain: {settings.EXPECTED_CHAIN_ID}\n"
        f"Token: {Web3.to_checksum_address(settings.TOKEN_CONTRACT_ADDRESS)}\n"
        f"Treasury: {Web3.to_checksum_address(settings.TREASURY_WALLET_ADDRESS)}\n"
        f"Transaction: {tx_hash.lower()}\n"
        f"Plan: {plan_type}\n"
        "I authorize crediting this payment to the account above."
    )


def _claim_signer(message: str, signature: str) -> str:
    try:
        if not re.fullmatch(r"0x[0-9a-fA-F]{130}", signature):
            raise ValueError("Invalid signature format")
        return Account.recover_message(encode_defunct(text=message), signature=signature)
    except Exception as exc:
        raise ValueError("Invalid wallet signature") from exc


@router.post("/claim-message")
async def payment_claim_message(
    body: TokenPaymentClaimRequest,
    current_user: User = Depends(get_current_user),
):
    """Return the exact EIP-191 message to sign locally with the paying wallet."""
    tx_hash = body.tx_hash.strip().lower()
    if not _is_valid_tx_hash(tx_hash):
        raise HTTPException(status_code=400, detail="Invalid transaction hash")
    try:
        _configured_token_amount(body.plan_type)
        message = _claim_message(current_user.id, tx_hash, body.plan_type)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"message": message}


async def _credit_verified_payment(
    db: AsyncSession, user_id: int, tx_hash: str, plan_type: str, lang: str,
) -> datetime:
    """Serialize extensions and commit the unique payment and expiry together.

    The caller must end its authentication read transaction before calling this.
    SQLite takes a write lock before reading; PostgreSQL locks the user's row.
    """
    days = 30 if plan_type == "monthly" else 365
    price_usd = settings.MONTHLY_PRICE_USD if plan_type == "monthly" else settings.YEARLY_PRICE_USD
    try:
        async with db.begin():
            dialect = db.get_bind().dialect.name
            if dialect == "sqlite":
                await db.execute(text("BEGIN IMMEDIATE"))
            elif dialect != "postgresql":
                raise RuntimeError("Unsupported payment database dialect")

            result = await db.execute(
                select(User).where(User.id == user_id).with_for_update()
                .execution_options(populate_existing=True)
            )
            user = result.scalar_one_or_none()
            if user is None:
                raise HTTPException(status_code=401, detail=await get_msg("user_not_found", lang))

            now = datetime.now(timezone.utc)
            base_time = user.subscription_expires_at
            if base_time and base_time.tzinfo is None:
                base_time = base_time.replace(tzinfo=timezone.utc)
            elif base_time:
                base_time = base_time.astimezone(timezone.utc)
            start_from = base_time if (base_time and base_time > now) else now
            expiry = start_from + timedelta(days=days)
            user.subscription_expires_at = expiry
            db.add(PaymentTransaction(
                user_id=user_id,
                tx_hash=tx_hash,
                plan_type=plan_type,
                amount_usd_equivalent=price_usd,
            ))
            await db.flush()
    except IntegrityError:
        # The context manager already rolled back the expiry and payment together.
        existing = await db.execute(
            select(PaymentTransaction.id).where(PaymentTransaction.tx_hash == tx_hash)
        )
        duplicate = existing.scalar_one_or_none() is not None
        await db.rollback()
        if duplicate:
            raise HTTPException(status_code=400, detail=await get_msg("tx_already_used", lang))
        raise
    return expiry


@router.post("/verify-token")
async def verify_token_payment(
    body: VerifyTokenPaymentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    tx_hash = body.tx_hash.strip().lower()
    if not _is_valid_tx_hash(tx_hash):
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    user_id = current_user.id
    try:
        _configured_token_amount(body.plan_type)
        message = _claim_message(user_id, tx_hash, body.plan_type)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Release the authentication read transaction before RPC and the fresh write
    # transaction. Rollback expires ORM objects, so only use the captured id.
    await db.rollback()
    try:
        signer = _claim_signer(message, body.signature)
        w3 = Web3(Web3.HTTPProvider(settings.RPC_URL, request_kwargs={"timeout": 12}))
        # BNB Chain block headers can have larger extraData than Ethereum mainnet.
        w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        _, sender = await asyncio.to_thread(_verify_receipt_payment, w3, tx_hash, body.plan_type)
        if signer.lower() != sender.lower():
            raise ValueError("Wallet signature does not match payment sender")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        raise HTTPException(status_code=400, detail=await get_msg("tx_not_found", lang))

    expiry = await _credit_verified_payment(db, user_id, tx_hash, body.plan_type, lang)
    return {
        "status": "ok",
        "message": await get_msg("subscription_activated", lang),
        "plan_type": body.plan_type,
        "subscription_expires_at": expiry,
    }
