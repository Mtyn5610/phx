"""Research-only left-to-right division with discrete neural feedback."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import resource
import sys
import tempfile
import time

import torch
from torch import nn
from torch.nn import functional as F
from safetensors.torch import load, save

import multiply as m
from column_net import EN, FA, NUM, display

FORMS = ("Divide {} by {}.", "{} تقسیم بر {} چند است؟")
BAD = ("Divide 1 by 0.", "۱ تقسیم بر ۰ چند است؟", "Divide 3 by 12.",
       "Divide 4 by -2.", "Divide -5 by 2.", "Divide 02 by 3.", "Divide 1.2 by 3.",
       "Divide 10000000000 by 1.", "Divide 1 by 2.\n", "Divide 1 by 02.",
       "۲ تقسیم بر ۱ چند است؟ اجرا", "۲ تقسیم بر \u202e۳ چند است؟", "x"*101)


def parse(q):
    if len(q) <= 100 and q.isprintable():
        for form in FORMS:
            pattern = re.escape(form).replace(r"\{\}", NUM, 1).replace(r"\{\}", "([1-9])")
            match = re.fullmatch(pattern, q.translate(EN))
            if match:
                return match.groups()


def network():
    # Fresh parameters; distinct state_dict namespace prevents operator mix-ups.
    net = nn.Sequential()
    net.add_module("division", m.network())
    return net


@torch.no_grad()
def predict(net, pairs):
    digits = torch.tensor([list(map(int, a)) for a, _ in pairs])
    divisor = torch.tensor([int(b) for _, b in pairs])
    state = torch.zeros_like(divisor)
    outputs = []
    for digit in digits.T:
        scores = net(m.encode(digit, divisor, state))
        if not torch.isfinite(scores).all():
            raise ValueError("invalid logits")
        outputs.append(scores[:, :10].argmax(1))
        state = scores[:, 10:].argmax(1)
    rows = torch.stack(outputs, 1).tolist()
    return [("".join(map(str, row)), r) for row, r in zip(rows, state.tolist(), strict=True)]


def reload(raw):
    net = network()
    schema = save(net.state_dict())
    end = 8 + int.from_bytes(schema[:8], "little")
    if len(raw) != len(schema) or raw[:end] != schema[:end]:
        raise ValueError("unexpected tensor layout")
    weights = load(raw)
    if not all(torch.isfinite(v).all() for v in weights.values()):
        raise ValueError("invalid weights")
    net.load_state_dict(weights)
    return net.eval()


# Offline supervision and scoring only.
def labels(a, b):
    state = 0
    for digit in map(int, a):
        q, nxt = divmod(10*state + digit, int(b))
        yield digit, int(b), state, q, nxt
        state = nxt


def split():
    rng = random.Random(819)
    train, test = [], []
    for b in range(1, 10):
        for a in range(1000):
            group = train if 10 <= a <= 89 or 100 <= a <= 899 else test
            group.append((str(a), str(b)))
        for width in (4, 6, 10):
            lo, hi = 10**(width-1), 10**width-1
            for a in [lo, hi] + rng.sample(range(lo+1, hi), 126):
                test.append((str(a), str(b)))
    if set(train) & set(test) or len(set(test)) != len(test):
        raise ValueError("split collision")
    return train, test


def fit(net, train):
    transitions = sorted({t for pair in train for t in labels(*pair)})
    digit, b, state, target, nxt = torch.tensor(transitions).T
    x = m.encode(digit, b, state)
    opt = torch.optim.Adam(net.parameters(), lr=.004)
    seen = torch.zeros(len(x), dtype=torch.bool)
    for _ in range(3000):
        ix = torch.randint(len(x), (192,))
        seen[ix] = True
        scores = net(x[ix])
        loss = F.cross_entropy(scores[:, :10], target[ix])
        loss += F.cross_entropy(scores[:, 10:], nxt[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()
    return int(seen.sum())


def evaluate(net, test):
    counts, misses = Counter(), Counter()
    for width in (1, 2, 3, 4, 6, 10):
        pairs = [p for p in test if len(p[0]) == width]
        raw = predict(net, pairs)
        for lang, form in zip(("en", "fa"), FORMS):
            qs = [form.format(*p) for p in pairs]
            parsed = [parse(q.translate(FA) if lang == "fa" else q) for q in qs]
            if parsed != pairs or predict(net, parsed) != raw:
                raise ValueError("language path mismatch")
        for (a, b), output in zip(pairs, raw, strict=True):
            q, r = divmod(int(a), int(b))
            expected = str(q).zfill(width)
            groups = ["all", "width"+str(width), "by"+b, "nonzero" if r else "zero",
                      "leading" if len(str(q)) < width else "no_padding"]
            counts.update(groups)
            if output != (expected, r):
                if not misses:
                    print("first miss", a, b, output)
                misses.update(groups)
    print("per language and neural", dict(counts), "misses", dict(misses))
    return all(misses[k]*20 <= n for k, n in counts.items())


def study():
    start = time.process_time()
    train, test = split()
    root = Path(tempfile.mkdtemp(prefix="divide-"))
    print(root, sha256(repr((train, test)).encode()).hexdigest(), flush=True)
    if any(parse(q) is not None for q in BAD):
        raise ValueError("invalid request accepted")
    for seed in (37, 83):
        torch.manual_seed(seed)
        net = network()
        n = fit(net, train)
        path = root / f"{seed}.safetensors"
        with path.open("xb") as f:
            f.write(save(net.state_dict()))
        raw = path.read_bytes()
        restored = reload(raw)
        if not all(torch.equal(a, b) for a, b in zip(net.parameters(), restored.parameters())):
            raise ValueError("reload mismatch")
        print(seed, n, sum(p.numel() for p in net.parameters()), len(raw), sha256(raw).hexdigest())
        print("accepted", evaluate(restored, test), "cumulative CPU", time.process_time()-start)
    print("peak KiB Linux", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study", action="store_true")
    group.add_argument("--ask", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.study:
        study()
    else:
        pair = parse(sys.stdin.read(102).removesuffix("\n"))
        if not pair or args.ask.is_symlink() or not args.ask.is_file():
            parser.error("unsupported request or missing weights")
        try:
            with args.ask.open("rb") as stream:
                model = reload(stream.read(100001))
            raw, remainder = predict(model, [pair])[0]
        except (OSError, ValueError):
            parser.error("invalid local checkpoint")
        print(json.dumps(dict(experimental=True, raw=raw, quotient=display(raw), remainder=remainder)))
