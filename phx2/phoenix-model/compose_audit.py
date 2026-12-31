"""Independent integer references for offline scoring only."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import random
import resource
import time

from compose import compose, display, p


def cases():
    rng = random.Random(9017)
    pairs = []
    for i in range(2, 6):
        for j in range(i, 6):
            seen = set()
            while len(seen) < 12:
                a, b = (rng.randrange(10**(k-1), 10**k) for k in (i,j))
                key = tuple(sorted((a,b)))
                if a != b and key not in seen:
                    seen.add(key)
                    pairs.append((a,b))
    return pairs


def reference(a, b):
    total = 0
    carry = False
    steps = []
    for i, digit in enumerate(reversed(str(b))):
        partial = a * int(digit)
        term = partial * 10**i
        width = max(len(str(total)), len(str(term))) + 1
        carry |= any(int(x)+int(y) >= 10 for x,y in
                     zip(str(total).zfill(width), str(term).zfill(width)))
        total += term
        steps.append((str(partial).zfill(len(str(a))+1), str(total).zfill(width)))
    return steps, carry


def audit(root, seed, pairs):
    nets = [p.read(root, op, seed) for op in ("multiply", "dual")]
    counts, errors = Counter(), Counter()

    def record(key, ok):
        counts[key] += 1
        errors[key] += int(not ok)

    def check(a, b, group):
        expected, carry = reference(a,b)
        trace = compose(*nets, str(a), str(b))
        for actual, gold in zip(trace, expected, strict=True):
            record("partial", actual[0] == gold[0])
            record("sum", actual[1] == gold[1])
        ok = trace[-1][1] == expected[-1][1] and display(trace[-1][1]) == str(a*b)
        record(group, ok)
        if group in ("forward", "reverse"):
            record(f"{len(str(a))}x{len(str(b))}", ok)
            record("carry" if carry else "no_carry", ok)
        return ok

    for a,b in pairs:
        forward = check(a,b,"forward")
        reverse = check(b,a,"reverse")
        record("paired", forward and reverse)
    for k in (0,1):
        check(k,99999,str(k))
        check(99999,k,str(k))
    check(0,0,"0")
    check(99999,99999,"max")
    check(10000,10000,"powers")
    print(seed, dict(counts), "errors", +errors)
    return all(errors[k]*20 <= counts[k] for k in counts) and counts["no_carry"] > 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path)
    args = parser.parse_args()
    start = time.process_time()
    pairs = cases()
    print(sha256(repr(pairs).encode()).hexdigest(), flush=True)
    results = [audit(args.weights, seed, pairs) for seed in (37,83)]
    print(time.process_time()-start, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    raise SystemExit(int(not all(results)))
