import pytest

from app.config import settings
from app.routes.payment_routes import (
    _configured_token_amount,
    _expected_token_units,
    _is_valid_tx_hash,
    _parse_chain_id,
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


@pytest.mark.parametrize("value", [None, "not-a-chain", ""])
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
