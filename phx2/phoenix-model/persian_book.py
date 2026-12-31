"""Pinned private historical prose pilot, Linux CPU."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import random
import resource
import sys
import tempfile
import time

SHA = "1f0230433315283c7080e86eafb499641d2f8b6d28207673de23f3485f32c974"


def pages(raw):
    if sha256(raw).hexdigest() != SHA:
        raise ValueError("Unexpected source")
    rows = [json.loads(line) for line in raw.decode().splitlines()]
    result = []
    for split, start in (("train", 42), ("heldout", 68)):
        group = [r for r in rows if r["split"] == split]
        if [r["scan_page"] for r in group] != list(range(start, start+4)):
            raise ValueError("Unexpected split")
        result.append("\n".join(r["text"] for r in group))
    return result


def stream(ids, seed, shuffled):
    tokens = ids.copy()
    if shuffled:
        random.Random(seed).shuffle(tokens)
    return tokens * 8


def main(path):
    import torch
    from lm_study import ByteBPETokenizer, PhoenixTransformer, ModelConfig, warm
    from phoenix_model.evaluate import restore
    start, cpu = time.perf_counter(), time.process_time()
    torch.set_num_threads(2)
    with path.open("rb") as f:
        train, test = pages(f.read(19120))
    tok = ByteBPETokenizer.train(train)
    ids = tok.encode(train)
    held = torch.tensor(tok.encode(test))
    for text in (train, test):
        if tok.decode(tok.encode(text)) != text:
            raise ValueError("Round trip failed")
    root = Path(tempfile.mkdtemp(prefix="mini-prose-", dir="/tmp"))
    config = dict(source=SHA, repeats=8, targets=len(ids)*8-1, held=len(held)-1,
                  script=sha256(Path(__file__).read_bytes()).hexdigest(), torch=torch.__version__)
    (root/"study.json").write_text(json.dumps(config))
    print(root, config)

    @torch.no_grad()
    def loss(model):
        total = 0.
        for i in range(0, len(held)-1, 128):
            part = held[i:i+129]
            total += model(part[None, :-1], part[None, 1:])[1].item() * (len(part)-1)
        return total / (len(held)-1)

    for seed in (37, 83):
        torch.manual_seed(seed)
        initial = PhoenixTransformer(replace(ModelConfig.mini(), vocab_size=tok.VOCAB_SIZE))
        print(seed, "initial", loss(initial.eval()))
        for shuffled in (False, True):
            run = root/f"{seed}-shuffle-{shuffled}"
            warm(stream(ids, seed, shuffled), tok, seed, run)
            model, vocab = restore(run)
            if vocab.to_dict() != tok.to_dict():
                raise ValueError("Tokenizer mismatch")
            print(run.name, loss(model))
    print(time.perf_counter()-start, time.process_time()-cpu, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
