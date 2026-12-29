"""Separate composition check. Sign and operand ordering follow neural class."""
import argparse
from pathlib import Path
import sys
import time

import torch
import four_portable as p
import relation as r

PINS = {37:"7e6aa1a2858fd9047a87a5bce6733caa2af9b6a5099c707db50b5724b81dd637",
        83:"d63469a6de30ab54b26e25163ec0a60624e53b2d30d17210b6a014c3ff2b038e"}


def subtract(net, pair, label):
    negative = label == 0
    ordered = pair[::-1] if negative else pair
    raw = p.dual.predict(net, (1,*ordered))
    return ("-" if negative else "") + (raw.lstrip("0") or "0")


def audit(model, dual):
    _,test,edges = r.data()
    for rows in (test,edges):
        labels = r.predict(model,rows)
        correct = sum(subtract(dual, pair, label) == str(int(pair[0])-int(pair[1]))
                      for pair,label in zip(rows,labels,strict=True))
        print(correct, len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", choices=PINS, type=int, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--dual", type=Path, required=True)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(1)
    try:
        model = r.read(args.models/f"{args.seed}.safetensors", PINS[args.seed])
        dual = p.read(args.dual,"dual",args.seed)
        if args.audit:
            start = time.process_time()
            audit(model,dual)
            print("CPU",time.process_time()-start)
        else:
            pair = r.parse(sys.stdin.read(32).removesuffix("\n"))
            print(subtract(dual,pair,r.predict(model,[pair])[0]))
    except (ValueError,OSError):
        parser.error("invalid input or checkpoint")
