"""Frozen experimental arithmetic CLI. Run with python -I -S."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent
if sys.flags.isolated:
    sys.path.append(str(ROOT))
import dual_portable as dual

PINS = {
    "dual": {
        37: "d651628374afa099d14e8c3aed212b3b1a217d73575d10348152c0e92a7bc9fa",
        83: "0515f24a3180601291bfd2ce1b7b801e5dc53ffb259ced15a028d6c7ace2dec7"},
    "multiply": {
        37: "64f194d69234af6fc5422f00145646a3e446b7972914f68b2aab4ba5fe705b3d",
        83: "bf28c9927da5d95b15cbb277456b609d982a8478ca7c67d107712f7b3d64b114"},
    "divide": {
        37: "255a1dc8254ee980394cd5941798a04d7ef0b87d6e864ef7ab56ab4a71babaf1",
        83: "faa7efa63ac829d2b2a30599715fd114755dc66e7512f27edb850a330c6d9b48"}}
LAYERS = (("0", 29, 128), ("2", 128, 96), ("4", 96, 19))


def parse(q):
    if len(q) <= 100 and q.isprintable():
        text = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        for op, forms, digit in (
            ("multiply", ("Multiply {} by {}.", "{} ضربدر {} چند است؟"), "([0-9])"),
            ("divide", ("Divide {} by {}.", "{} تقسیم بر {} چند است؟"), "([1-9])")):
            for form in forms:
                pattern = re.escape(form).replace(r"\{\}", "(0|[1-9][0-9]{0,9})", 1)
                match = re.fullmatch(pattern.replace(r"\{\}", digit), text)
                if match:
                    return op, *match.groups()
    return dual.parse(q)


def header(op):
    prefix = "division." if op == "divide" else ""
    schema = {}
    offset = 0
    for layer, width, count in LAYERS:
        for name, shape in (("bias", [count]), ("weight", [count, width])):
            end = offset + 4*math.prod(shape)
            schema[prefix+layer+"."+name] = dict(dtype="F32", shape=shape, data_offsets=[offset,end])
            offset = end
    data = json.dumps(schema, separators=(",", ":")).encode()
    data += b" " * (-len(data) % 8)
    return struct.pack("<Q", len(data)) + data


def decode(op, raw):
    head = header(op)
    if len(raw) != len(head)+72268 or not raw.startswith(head):
        raise ValueError
    values = struct.unpack("<18067f", raw[len(head):])
    if not all(map(math.isfinite, values)):
        raise ValueError
    layers = []
    offset = 0
    for _, width, count in LAYERS:
        biases = values[offset:offset+count]
        offset += count
        rows = []
        for bias in biases:
            rows.append((bias, values[offset:offset+width]))
            offset += width
        layers.append(rows)
    return layers


def read(root, op, seed):
    path = root / f"{op}-{seed}.safetensors"
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(73001)
    if hashlib.sha256(raw).hexdigest() != PINS[op][seed]:
        raise ValueError
    return dual.verify(raw) if op == "dual" else decode(op, raw)


def cell(net, digit, operand, state):
    x = [0.0]*29
    x[digit] = x[10+operand] = x[20+state] = 1.0
    for i, layer in enumerate(net):
        x = [b + sum(map(float.__mul__, w, x)) for b, w in layer]
        if i < 2:
            x = [max(0.0, v) for v in x]
    return max(range(10), key=x.__getitem__), max(range(9), key=x[10:].__getitem__)


def predict(net, op, a, b):
    state = 0
    out = []
    for digit in (a if op == "divide" else a[::-1]+"0"):
        value, state = cell(net, int(digit), int(b), state)
        out.append(str(value))
    if op == "divide":
        return "".join(out), state
    return "".join(reversed(out)), None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, choices=(37,83), required=True)
    seed = parser.parse_args().seed
    try:
        req = parse(sys.stdin.read(102).removesuffix("\n"))
    except ValueError:
        parser.error("Unsupported request")
    op = "dual" if req[0] in (0,1) else req[0]
    try:
        net = read(ROOT, op, seed)
    except (OSError, ValueError):
        parser.error("Missing or untrusted checkpoint")
    raw, remainder = (dual.predict(net, req), None) if op == "dual" else predict(net, *req)
    print(json.dumps(dict(experimental=True, raw=raw, result=raw.lstrip("0") or "0",
                          remainder=remainder)))


if __name__ == "__main__":
    main()
