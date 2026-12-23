import pytest

from app.routes.payment_routes import _expected_token_units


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
