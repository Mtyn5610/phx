"""Offline, single-edition research reader. See BOOK_FA.md."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

SHA = "4e619959e8fdeb4f87408771e66ee3cf9d6332e19d5f40398804bafb23946b9d"
SECTIONS = {"I": (172, 676), "II": (682, 1142), "III": (1148, 1624), "IV": (1629, 2479)}
TITLE = "Augustus De Morgan, Elements of Arithmetic (1858), Book I"


def extract(lines, section, first, last):
    start = first
    for i in range(first, last + 2):
        if i <= last and lines[i-1].strip():
            continue
        block = lines[start-1:i-1]
        text = " ".join(block)
        if (re.match(r"^\d+\. [A-Za-z]", text) and len(text) <= 2400
                and not re.search(r'\[|\]|“|”|fig\.|illustration| {3}', text, re.I)
                and not any(line.startswith(" ") for line in block)):
            yield dict(section=section, lines=[start, i-1], quote=text)
        start = i + 1


def read(data):
    if len(data) > 1000000 or sha256(data).hexdigest() != SHA:
        raise ValueError("Unexpected edition")
    lines = data.decode("utf-8-sig").splitlines()
    return [row for section, bounds in SECTIONS.items()
            for row in extract(lines, section, *bounds)]


def find(rows, query):
    if not 1 <= len(query) <= 200 or not query.isprintable():
        raise ValueError("Invalid query")
    words = set(re.findall("[a-z]+", query.lower()))
    words -= set("the a an what which is are was of to in how does and".split())
    if not words or re.search("[^a-zA-Z ?.,]", query):
        return None
    hits = [r for r in rows if words <= set(re.findall("[a-z]+", r["quote"].lower()))]
    return min(hits, key=lambda r: len(r["quote"]), default=None)


def pilot(rows):
    import resource
    import time
    from dataclasses import replace
    from tempfile import TemporaryDirectory
    import torch
    from lm_study import warm, ByteBPETokenizer, PhoenixTransformer, ModelConfig
    from phoenix_model.evaluate import restore

    start = time.perf_counter()
    torch.set_num_threads(2)
    train, test = [[r["quote"] for r in rows if (r["section"] == "IV") == held]
                   for held in (False, True)]
    if set(train) & set(test) or not train or not test:
        raise ValueError("Invalid split")
    tok = ByteBPETokenizer.train("\n".join(train))
    ids = tok.encode("\n".join(train))
    held = torch.tensor(tok.encode("\n".join(test)))
    if len(ids) > 50000 or len(held) > 25000:
        raise ValueError("Token budget")

    @torch.no_grad()
    def loss(model):
        total = 0.
        for i in range(0, len(held)-1, 128):
            part = held[i:i+129]
            total += model(part[None, :-1], part[None, 1:])[1].item() * (len(part)-1)
        return total / (len(held)-1)

    torch.manual_seed(37)
    before = loss(PhoenixTransformer(replace(ModelConfig.mini(), vocab_size=tok.VOCAB_SIZE)).eval())
    with TemporaryDirectory() as tmp:
        run = Path(tmp)/"mini"
        warm(ids, tok, 37, run)
        after = loss(restore(run)[0])
    return dict(train=len(train), test=len(test), positions=len(ids)-1, held=len(held)-1,
                before=before, after=after, seconds=time.perf_counter()-start,
                peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("book", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query")
    group.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if not args.book.is_file() or args.book.is_symlink():
        parser.error("Regular local file required")
    with args.book.open("rb") as f:
        rows = read(f.read(1000001))
    print(json.dumps(pilot(rows) if args.pilot else
                     dict(source=TITLE, sha256=SHA, match=find(rows, args.query))))
