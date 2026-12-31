"""Offline interval check for the pinned dual_portable cell. No inference imports this."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path

import dual_portable as portable

S = 1 << 48
EPS = S // 512
LIMIT = 25*S//4
PAD = S >> 24


def fixed(value):
    n, d = value.as_integer_ratio()
    if S % d:
        raise ValueError("not exactly representable")
    return n * (S // d)


def affine(weights, bias, intervals):
    lo = hi = bias * S
    magnitude = abs(lo)
    for w, (a, b) in zip(weights, intervals, strict=True):
        u, v = w*a, w*b
        magnitude += max(abs(u), abs(v))
        if w < 0:
            u, v = v, u
        lo += u
        hi += v
    if magnitude > 100000*S*S or len(weights) > 128:
        raise ValueError("rounding budget exceeded")
    return lo//S - PAD, -((-hi)//S) + PAD


def reference(op, left, right, incoming):
    value = left - right - incoming if op else left + right + incoming
    return value % 10, int(not 0 <= value <= 9)


def margins(outputs, digit, outgoing):
    rival = max(hi for i, (_, hi) in enumerate(outputs[:10]) if i != digit)
    low, high = outputs[10]
    return outputs[digit][0] - rival, (low if outgoing else -high) - LIMIT


def transition(layers, op, left, right, incoming, part):
    x = [(0, 0)]*23
    x[left] = x[10+right] = x[20+op] = (S, S)
    start = (S-EPS if incoming else 0) + part*(EPS//4)
    x[-1] = (start, start + EPS//4)
    for name, rows in layers:
        x = [affine(w, b, x) for w, b in rows]
        if name != "out":
            x = [(max(0, a), max(0, b)) for a, b in x]
    return margins(x, *reference(op, left, right, incoming))


def audit(raw):
    net = portable.verify(raw)
    layers = []
    for name in ("cell.0", "cell.2", "out"):
        rows = [(list(map(fixed, w)), fixed(b)) for w, b in
                zip(net[name+".weight"], net[name+".bias"], strict=True)]
        layers.append((name, rows))
    result = {"sha256": hashlib.sha256(raw).hexdigest(), "failed": []}
    for op, label in enumerate(("add", "subtract")):
        rows = {}
        for key in itertools.product(range(10), range(10), range(2)):
            parts = [transition(layers, op, *key, j) for j in range(4)]
            rows[key] = tuple(map(min, zip(*parts)))
            if min(rows[key]) <= 0:
                result["failed"].append((label, *key))
        result[label] = {"count": len(rows)}
        for i, metric in enumerate(("digit_gap", "state_slack")):
            worst = min(rows, key=lambda k: rows[k][i])
            result[label][metric] = (rows[worst][i]/S, worst)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path, nargs=2)
    results = []
    for path in parser.parse_args().weights:
        with path.open("rb") as stream:
            results.append(audit(stream.read(portable.SIZE+1)))
    if {r["sha256"] for r in results} != portable.PINS:
        parser.error("both distinct frozen checkpoints required")
    print(json.dumps(results))
    raise SystemExit(int(any(r["failed"] for r in results)))
