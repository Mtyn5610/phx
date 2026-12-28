"""Experimental fixed orchestration of two frozen neural cells."""
import argparse
import json
from pathlib import Path
import re
import sys

if sys.flags.isolated:
    sys.path.append(str(Path(__file__).resolve().parent))
import four_portable as p


def parse(q):
    if len(q) <= 100 and q.isprintable():
        text = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        for form in ("Multiply {} by {}.", "{} ضربدر {} چند است؟"):
            pattern = re.escape(form).replace(r"\{\}", "(0|[1-9][0-9]{0,4})")
            match = re.fullmatch(pattern, text)
            if match:
                return match.groups()
    raise ValueError("unsupported input")


def display(raw):
    return raw.lstrip("0") or "0"


def compose(mul, add, a, b):
    if not all(re.fullmatch(r"0|[1-9][0-9]{0,4}", s) for s in (a,b)):
        raise ValueError("out of domain")
    trace = []
    total = "0"
    zeros = ""
    for digit in reversed(b):
        partial, _ = p.predict(mul, "multiply", a, digit)
        term = display(partial + zeros)
        if len(term) > 10:
            raise ValueError("term overflow")
        raw = p.dual.predict(add, (0, total, term))
        total = display(raw)
        if len(total) > 10:
            raise ValueError("accumulator overflow")
        trace.append((partial, raw))
        zeros += "0"
    return trace


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=(37,83), required=True)
    args = parser.parse_args()
    try:
        a, b = parse(sys.stdin.read(102).removesuffix("\n"))
        nets = [p.read(args.weights, op, args.seed) for op in ("multiply", "dual")]
        steps = compose(*nets, a, b)
    except (ValueError, OSError):
        parser.error("unsupported request, invalid weights or overflow")
    print(json.dumps(dict(experimental=True, steps=steps, result=display(steps[-1][1]))))
