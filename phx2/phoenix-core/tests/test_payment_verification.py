from decimal import localcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3

from app.config import settings
from app.routes.payment_routes import (
    ERC20_TRANSFER_TOPIC,
    _claim_message,
    _claim_signer,
    _configured_token_amount,
    _expected_token_units,
    _is_valid_tx_hash,
    _parse_chain_id,
    _verify_receipt_payment,
)


@pytest.mark.parametrize(
    ("amount", "decimals", "expected"),
    [
        ("3", 18, 3_000_000_000_000_000_000),
        ("21.5", 6, 21_500_000),
        ("0.000001", 6, 1),
    ],
)
def test_expected_token_units_uses_exact_decimal_math(amount, decimals, expected):
    assert _expected_token_units(amount, decimals) == expected


@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity", "1.0000001"])
def test_expected_token_units_rejects_invalid_or_unrepresentable_amounts(amount):
    with pytest.raises(ValueError):
        _expected_token_units(amount, 6)


def test_token_amount_configuration_is_per_plan(monkeypatch):
    monkeypatch.setattr(settings, "MONTHLY_TOKEN_AMOUNT", "3")
    monkeypatch.setattr(settings, "YEARLY_TOKEN_AMOUNT", None)

    assert _configured_token_amount("monthly") == "3"
    with pytest.raises(ValueError, match="Yearly"):
        _configured_token_amount("yearly")


@pytest.mark.parametrize(("value", "expected"), [(56, 56), ("56", 56), ("0x38", 56)])
def test_parse_chain_id_accepts_web3_int_decimal_and_hex(value, expected):
    assert _parse_chain_id(value) == expected


@pytest.mark.parametrize("value", [None, "not-a-chain", "", True, 56.9, 0, -56])
def test_parse_chain_id_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        _parse_chain_id(value)


@pytest.mark.parametrize(
    "tx_hash",
    [
        "0x" + "a" * 64,
        "0x" + "A" * 64,
    ],
)
def test_transaction_hash_requires_prefixed_32_byte_hex(tx_hash):
    assert _is_valid_tx_hash(tx_hash)


@pytest.mark.parametrize("tx_hash", ["a" * 64, "0x" + "g" * 64, "0x1234", "0x" + "a" * 65])
def test_transaction_hash_rejects_invalid_formats(tx_hash):
    assert not _is_valid_tx_hash(tx_hash)


def test_exact_amount_is_independent_of_context_precision():
    with localcontext() as ctx:
        ctx.prec = 6
        assert _expected_token_units("148936171.123456789012345678", 18) == (
            148_936_171_123_456_789_012_345_678
        )
        with pytest.raises(ValueError):
            _expected_token_units("148936171.1234567890123456789", 18)


@pytest.mark.parametrize("amount", ["1e1000000", "1e-1000000", str(2 ** 256)])
def test_extreme_amounts_fail_closed(amount):
    with pytest.raises(ValueError):
        _expected_token_units(amount, 0)


TX_HASH = "0x" + "ab" * 32
BLOCK_HASH = "0x" + "cd" * 32
SENDER = Web3.to_checksum_address("0x" + "11" * 20)
OTHER = Web3.to_checksum_address("0x" + "22" * 20)


def _address_topic(address):
    return "0x" + "0" * 24 + address[2:].lower()


def _transfer_log(sender, recipient, amount=3_000_000, address=None):
    return {
        "address": address or settings.TOKEN_CONTRACT_ADDRESS,
        "topics": [ERC20_TRANSFER_TOPIC, _address_topic(sender), _address_topic(recipient)],
        "data": "0x" + format(amount, "064x"),
        "removed": False,
    }


@pytest.fixture
def receipt_case(monkeypatch):
    monkeypatch.setattr(settings, "MONTHLY_TOKEN_AMOUNT", "3")
    monkeypatch.setattr(settings, "YEARLY_TOKEN_AMOUNT", "21")
    monkeypatch.setattr(settings, "EXPECTED_CHAIN_ID", 56)
    monkeypatch.setattr(settings, "REQUIRED_PAYMENT_CONFIRMATIONS", 15)
    receipt = {
        "status": 1, "transactionHash": TX_HASH, "blockNumber": 100,
        "blockHash": BLOCK_HASH,
        "logs": [_transfer_log(SENDER, settings.TREASURY_WALLET_ADDRESS)],
    }
    tx = {
        "hash": TX_HASH, "chainId": 56, "to": settings.TOKEN_CONTRACT_ADDRESS,
        "from": SENDER, "blockNumber": 100, "blockHash": BLOCK_HASH,
    }
    eth = Mock()
    eth.chain_id = 56
    eth.block_number = 114
    eth.get_transaction_receipt.return_value = receipt
    eth.get_transaction.return_value = tx
    eth.get_block.return_value = {"hash": BLOCK_HASH}
    eth.contract.return_value.functions.decimals.return_value.call.return_value = 6
    return SimpleNamespace(eth=eth), tx, receipt


def test_mocked_receipt_accepts_exact_confirmed_payment(receipt_case):
    w3, _, _ = receipt_case
    assert _verify_receipt_payment(w3, TX_HASH, "monthly") == (3_000_000, SENDER)
    w3.eth.get_block.assert_called_once_with(100)


def test_mocked_receipt_accepts_byte_values_and_sums_transfer_logs(receipt_case):
    w3, _, receipt = receipt_case
    receipt["logs"] = [
        _transfer_log(SENDER, settings.TREASURY_WALLET_ADDRESS, 1_000_000),
        _transfer_log(SENDER, settings.TREASURY_WALLET_ADDRESS, 2_000_000),
        _transfer_log(SENDER, settings.TREASURY_WALLET_ADDRESS, 99, address=OTHER),
    ]
    for log in receipt["logs"]:
        log["topics"] = [bytes.fromhex(t[2:]) for t in log["topics"]]
        log["data"] = bytes.fromhex(log["data"][2:])
    assert _verify_receipt_payment(w3, TX_HASH, "monthly") == (3_000_000, SENDER)


@pytest.mark.parametrize("failure", [
    "rpc_chain", "tx_chain", "failed_status", "tx_hash", "receipt_hash",
    "tx_block", "tx_block_hash", "foreign_contract", "insufficient_confirmations",
    "noncanonical_block", "wrong_log_contract", "wrong_sender", "wrong_recipient",
    "underpayment", "overpayment", "removed", "bad_topic", "bad_data", "wrong_plan",
    "no_logs", "missing_receipt",
])
def test_mocked_receipt_rejects_invalid_payment(receipt_case, failure):
    w3, tx, receipt = receipt_case
    log = receipt["logs"][0]
    plan = "monthly"
    if failure == "rpc_chain":
        w3.eth.chain_id = 1
    elif failure == "tx_chain":
        tx["chainId"] = 1
    elif failure == "failed_status":
        receipt["status"] = 0
    elif failure == "tx_hash":
        tx["hash"] = "0x" + "ab" * 31 + "aa"
    elif failure == "receipt_hash":
        receipt["transactionHash"] = BLOCK_HASH
    elif failure == "tx_block":
        tx["blockNumber"] = 99
    elif failure == "tx_block_hash":
        tx["blockHash"] = TX_HASH
    elif failure == "foreign_contract":
        tx["to"] = OTHER
    elif failure == "insufficient_confirmations":
        w3.eth.block_number = 113
    elif failure == "noncanonical_block":
        w3.eth.get_block.return_value = {"hash": TX_HASH}
    elif failure == "wrong_log_contract":
        log["address"] = OTHER
    elif failure == "wrong_sender":
        log["topics"][1] = _address_topic(OTHER)
    elif failure == "wrong_recipient":
        log["topics"][2] = _address_topic(OTHER)
    elif failure == "underpayment":
        log["data"] = "0x" + format(2_999_999, "064x")
    elif failure == "overpayment":
        log["data"] = "0x" + format(3_000_001, "064x")
    elif failure == "removed":
        log["removed"] = True
    elif failure == "bad_topic":
        log["topics"][1] = "0x" + "f" * 24 + SENDER[2:].lower()
    elif failure == "bad_data":
        log["data"] = "0x2dc6c0"
    elif failure == "wrong_plan":
        plan = "yearly"
    elif failure == "no_logs":
        receipt["logs"] = []
    elif failure == "missing_receipt":
        w3.eth.get_transaction_receipt.return_value = None

    with pytest.raises(ValueError):
        _verify_receipt_payment(w3, TX_HASH, plan)


def test_claim_signature_is_bound_to_account_transaction_plan_and_domain(monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_CLAIM_DOMAIN", "test.example.invalid")
    wallet = Account.create()
    original = _claim_message(1, TX_HASH, "monthly")
    signature = Web3.to_hex(wallet.sign_message(encode_defunct(text=original)).signature)
    assert _claim_signer(original, signature) == wallet.address
    assert _claim_signer(_claim_message(2, TX_HASH, "monthly"), signature) != wallet.address
    assert _claim_signer(_claim_message(1, TX_HASH, "yearly"), signature) != wallet.address
    assert _claim_signer(_claim_message(1, BLOCK_HASH, "monthly"), signature) != wallet.address
    monkeypatch.setattr(settings, "PAYMENT_CLAIM_DOMAIN", "another.example.invalid")
    assert _claim_signer(_claim_message(1, TX_HASH, "monthly"), signature) != wallet.address


def test_unconfigured_claim_domain_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_CLAIM_DOMAIN", None)
    with pytest.raises(ValueError, match="domain"):
        _claim_message(1, TX_HASH, "monthly")
