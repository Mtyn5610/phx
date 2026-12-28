"""Closed-book response transfer. Private Linux scratch runs only."""
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import resource
import sys
import tempfile
import time

from book_probe import SHA, read

SEEN = [
    ("Which Latin word for a small stone gave calculation its name?", "calculus"),
    ("What object could represent each rider when counting a troop?", "pebble"),
    ("Which operation combines quantities using a cross sign?", "addition"),
    ("Which operation takes a lesser quantity away?", "subtraction"),
    ("Which operation abbreviates repeated adding of equal quantities?", "multiplication"),
    ("Which name did the author give seventeen in five heaps of seventeen?", "multiplicand"),
    ("What did five heaps of seventeen pebbles yield in figures?", "85"),
    ("Which mark is appended on the right to multiply by ten?", "cipher"),
]
HELD = [
    ("In article 69 what numeral denotes the original quantity?", "156"),
    ("Which numeral names the group size in article 69?", "13"),
    ("What larger starting numeral replaces the earlier example in article 72?", "159"),
    ("How many full groups are obtained in article 72, in digits?", "12"),
    ("How many units are left in article 72, in digits?", "3"),
    ("Which numeral is the starting amount in the worked example of article 86?", "200"),
]


def pairs(split):
    colors = "red blue gold green pink black white brown".split()
    templates = {
        "train": ["What shade marks {}?", "Which color labels {}?", "Give the hue of {}.",
                  "Name the tint on {}.", "What color is on {}?", "Report the shade for {}."],
        "val": ["State the color assigned to {}."],
        "test": ["Which shade belongs to {}?"],
    }
    names = "miva joru peka falo zuri kivo luma rani".split()
    return [(q.format(n), c) for q in templates[split] for n, c in zip(names, colors)]


def measure(items, predict):
    counts = dict(shape=0, exact=0, refusal=0, other=0, invalid=0)
    for q, gold in items:
        out = predict(q)
        if not out or not re.fullmatch("[a-zA-Z]+|[0-9]+", out):
            counts["invalid"] += 1
            continue
        counts["shape"] += 1
        counts["exact" if out == gold else "refusal" if out == "unknown" else "other"] += 1
    return counts


def main(source):
    import torch
    from lm_study import warm, ByteBPETokenizer, fit, prompt, load_mini, answer
    start, cpu = time.perf_counter(), time.process_time()
    torch.set_num_threads(2)
    with source.open("rb") as f:
        rows = read(f.read(1000001))
    text = "\n".join(r["quote"] for r in rows if r["section"] != "IV")
    if any(q in text for q, _ in SEEN + HELD):
        raise ValueError("Question overlap")
    root = Path(tempfile.mkdtemp(prefix="mini-format-", dir="/tmp"))
    print(root, flush=True)
    manifest = dict(files={}, families={}, source=SHA, repeats=3,
                    script=sha256(Path(__file__).read_bytes()).hexdigest())
    for split in ("train", "val"):
        examples = [dict(language="en", family=split, turns=[q, a]) for q,a in pairs(split)]
        raw = "".join(json.dumps(r)+"\n" for r in examples).encode()
        (root/f"{split}.jsonl").write_bytes(raw)
        manifest["files"][split] = dict(examples=len(examples), sha256=sha256(raw).hexdigest())
        manifest["families"][split] = split
        if split == "train":
            tok = ByteBPETokenizer.train("\n".join(prompt(r)+r["turns"][1] for r in examples),
                                         target_vocab_size=512)
    (root/"manifest.json").write_text(json.dumps(manifest))
    for seed in (37, 83):
        for arm in ("ordered", "shuffled"):
            base = root/f"{seed}-{arm}"
            base.mkdir()
            ids = tok.encode(text)
            if arm == "shuffled":
                random.Random(seed).shuffle(ids)
            if len(ids)*3 > 120000:
                raise ValueError("Budget")
            warm(ids*3, tok, seed, base/"lm")
            opts = dict(seed=seed, lm_run=base/"lm", shuffle=True)
            fit(root, base/"half", 80, **opts)
            metrics = fit(root, base/"end", 80, resume=base/"half", **opts)
            if metrics["steps"] != 160:
                raise RuntimeError("Resume failed")
            model, vocab = load_mini(base/"end")

            def predict(q):
                return answer(model, vocab, q, "en", max_new_tokens=18)["answer"]

            print(json.dumps(dict(seed=seed, arm=arm, targets=len(ids)*3-1,
                                  format_test=measure(pairs("test"), predict),
                                  seen=measure(SEEN, predict), held=measure(HELD, predict))), flush=True)
    print(time.perf_counter()-start, time.process_time()-cpu, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
