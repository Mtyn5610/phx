"""Separate CPU research experiment. No scoring oracle in parse or predict."""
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

from safetensors.torch import load, save
import torch
from torch import nn
from torch.nn import functional as F

from column_net import EN, FA, NUM, display

FORMS = ("Multiply {} by {}.", "{} ضربدر {} چند است؟")
BAD = ("Multiply 1 by 10.", "Multiply -1 by 3.", "Multiply 1 by -3.",
       "Multiply 01 by 9.", "Multiply 10000000000 by 2.", "Multiply 1.2 by 3.",
       "Multiply 1 by 2.\n", "۲ ضربدر ۱۲ چند است؟", "۱ ضربدر ۳ چند است؟ اجرا",
       "۲ ضربدر \u202e۳ چند است؟", "Add 3 and 4.", "x"*101)


def parse(q):
    if len(q) <= 100 and q.isprintable():
        for form in FORMS:
            pattern = re.escape(form).replace(r"\{\}", NUM, 1).replace(r"\{\}", "([0-9])")
            match = re.fullmatch(pattern, q.translate(EN))
            if match:
                return match.groups()


def network():
    return nn.Sequential(nn.Linear(29, 128), nn.ReLU(), nn.Linear(128, 96),
                         nn.ReLU(), nn.Linear(96, 19))


def encode(digit, multiplier, state):
    return torch.cat([F.one_hot(digit, 10), F.one_hot(multiplier, 10),
                      F.one_hot(state, 9)], 1).float()


@torch.no_grad()
def predict(net, pairs):
    width = max(len(a) for a, _ in pairs) + 1
    columns = torch.tensor([list(map(int, a.zfill(width)[::-1])) for a, _ in pairs])
    multiplier = torch.tensor([int(b) for _, b in pairs])
    state = torch.zeros_like(multiplier)
    digits = []
    for digit in columns.T:
        scores = net(encode(digit, multiplier, state))
        if not torch.isfinite(scores).all():
            raise ValueError("invalid logits")
        digits.append(scores[:, :10].argmax(1))
        state = scores[:, 10:].argmax(1)
    return ["".join(map(str, row)) for row in torch.stack(digits[::-1], 1).tolist()]


def reload(raw):
    net = network()
    template = save(net.state_dict())
    end = 8 + int.from_bytes(template[:8], "little")
    if len(raw) != len(template) or raw[:end] != template[:end]:
        raise ValueError("invalid layout")
    weights = load(raw)
    if not all(torch.isfinite(v).all() for v in weights.values()):
        raise ValueError("invalid weights")
    net.load_state_dict(weights)
    return net.eval()


# Offline labels and study only.
def labels(a, b):
    state = 0
    for digit in map(int, a[::-1] + "0"):
        nxt, result = divmod(digit * int(b) + state, 10)
        yield digit, int(b), state, result, nxt
        state = nxt


def split():
    rng = random.Random(731)
    train, test = [], []
    for b in range(10):
        for a in range(1000):
            (test if a < 10 or a % 10 == 5 else train).append((str(a), str(b)))
        for width in (4, 6, 10):
            low, high = 10**(width-1), 10**width-1
            for a in [low, high] + rng.sample(range(low+1, high), 126):
                test.append((str(a), str(b)))
    if set(train) & set(test) or len(set(test)) != len(test):
        raise ValueError("split collision")
    return train, test


def fit(net, train):
    transitions = sorted({t for pair in train for t in labels(*pair)})
    digit, b, state, target, nxt = torch.tensor(transitions).T
    x = encode(digit, b, state)
    opt = torch.optim.Adam(net.parameters(), lr=.004)
    for _ in range(3000):
        ix = torch.randint(len(x), (192,))
        scores = net(x[ix])
        loss = F.cross_entropy(scores[:, :10], target[ix])
        loss += F.cross_entropy(scores[:, 10:], nxt[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()
    return len(x)


def evaluate(net, test):
    counts, misses = Counter(), Counter()
    for width in (1, 2, 3, 4, 6, 10):
        pairs = [p for p in test if len(p[0]) == width]
        raw = predict(net, pairs)
        for lang, form in zip(("en", "fa"), FORMS):
            questions = [form.format(*p) for p in pairs]
            parsed = [parse(q.translate(FA) if lang == "fa" else q) for q in questions]
            if parsed != pairs or predict(net, parsed) != raw:
                raise ValueError("language path mismatch")
        for (a, b), output in zip(pairs, raw, strict=True):
            flags = "".join(str(int(t[-1] != 0)) for t in labels(a, b))
            groups = ["all", "width"+str(width), "by"+b, "carry" if "1" in flags else "none"]
            if "111" in flags:
                groups.append("chain")
            counts.update(groups)
            if output != str(int(a)*int(b)).zfill(width+1):
                if not misses:
                    print("first miss", a, b, output)
                misses.update(groups)
    print("per language and neural", dict(counts), "misses", dict(misses))
    return all(misses[k]*20 <= n for k, n in counts.items())


def study():
    start = time.process_time()
    train, test = split()
    root = Path(tempfile.mkdtemp(prefix="multiply-"))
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
            raw = predict(model, [pair])[0]
        except (OSError, ValueError):
            parser.error("invalid local checkpoint")
        print(json.dumps(dict(experimental=True, raw=raw, answer=display(raw))))
