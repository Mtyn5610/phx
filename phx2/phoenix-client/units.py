"""Offline affine unit conversion in millionths, ties away from zero."""
import json
from pathlib import Path
import re

from duration import DIGITS

TABLE = Path(__file__).resolve().parents[1] / "phoenix-app/assets/units_v1.json"
UNITS = {alias: (symbol, kind, factor, offset)
         for symbol, kind, factor, offset, names in json.loads(TABLE.read_text(encoding="utf-8"))
         for alias in [symbol, *names.split()]}
SCALE = 10**6


def convert(text):
    if len(text.encode()) > 160:
        return None
    text = text.translate(DIGITS).translate(str.maketrans("٫−يك", ".-یک"))
    fields = re.split(" +", text.strip(" "))
    if len(fields) != 4 or fields[2] not in ("to", "به"):
        return None
    value, src, _, dst = fields
    if not re.fullmatch(r"[+-]?[0-9]{1,9}(?:\.[0-9]{1,6})?", value):
        return None
    if src not in UNITS or dst not in UNITS:
        return None
    _, kind, factor, offset = UNITS[src]
    symbol, target, divisor, bias = UNITS[dst]
    whole, _, fraction = value.partition(".")
    units = int(whole + fraction.ljust(6, "0"))
    base = units * factor + offset
    if kind != target or base < 0:
        return None
    delta = base - bias
    q, r = divmod(abs(delta), divisor)
    q += 2 * r >= divisor
    sign = "-" if delta < 0 and q else ""
    number = f"{q // SCALE}.{q % SCALE:06}".rstrip("0").rstrip(".")
    return f"{sign}{number} {symbol}"
