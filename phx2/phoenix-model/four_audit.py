"""Offline audit only. Reference logic is excluded from the portable bundle."""
import argparse
from pathlib import Path

import torch
import divide
import multiply
import four_portable as p


def audit(root, module, seed):
    op = module.__name__
    net = p.read(root, op, seed)
    path = root / f"{op}-{seed}.safetensors"
    with path.open("rb") as stream:
        data = stream.read(73001)
    if p.hashlib.sha256(data).hexdigest() != p.PINS[op][seed]:
        raise ValueError("checkpoint changed")
    model = module.reload(data)
    checks = []
    for b in range(int(module is divide), 10):
        for state in range(max(1, b)):
            for digit in range(10):
                if module is divide:
                    expected = divmod(10*state+digit, b)
                else:
                    carry, result = divmod(digit*b+state, 10)
                    expected = result, carry
                checks.append((digit, b, state, expected))
    with torch.no_grad():
        scores = model(multiply.encode(*torch.tensor([c[:3] for c in checks]).T))
    outputs = zip(scores[:, :10].argmax(1).tolist(), scores[:, 10:].argmax(1).tolist())
    for (digit, b, state, expected), pair in zip(checks, outputs, strict=True):
        if pair != expected or p.cell(net, digit, b, state) != expected:
            raise ValueError((op, seed, digit, b, state))
    _, test = module.split()
    count = 0
    for width in (1, 2, 3, 4, 6, 10):
        pairs = [pair for pair in test if len(pair[0]) == width][::12]
        for pair, output in zip(pairs, module.predict(model, pairs), strict=True):
            expected = output if module is divide else (output, None)
            if p.predict(net, op, *pair) != expected:
                raise ValueError((op, seed, pair))
            count += 1
    print(op, seed, "transitions", len(checks), "sequence parity", count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    for task in (multiply, divide):
        for s in (37, 83):
            audit(args.root, task, s)
