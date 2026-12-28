"""Closed-book terminology diagnostic. CPU only, no saved runs."""
import json
from pathlib import Path
import random
import re
import resource
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from book_probe import read

# Frozen before training. Definition pairs from articles 29,39,48 and 69,72.
TESTS = {
    "seen_section": {
        "sum": ("What is the total obtained by adding quantities?", "What do we call the result of adding several amounts?"),
        "difference": ("What measures the gap between two unequal amounts?", "What is the result of subtracting one quantity from another?"),
        "product": ("What is the outcome of multiplying two quantities?", "What do we call the result of multiplying two numbers?"),
        "multiplier": ("Which factor specifies how many copies to take?", "Which term names the count of repetitions in multiplication?"),
    },
    "held_section": {
        "dividend": ("What is the original amount being divided?", "Which input is split into equal groups?"),
        "divisor": ("Which number do we divide by?", "What names the denominator in a division operation?"),
        "quotient": ("What is the whole number result of division?", "Which term counts the complete groups after division?"),
        "remainder": ("What is left over after integer division?", "What names the surplus outside the complete groups?"),
    },
}


def stream(ids, seed, shuffled):
    data = ids.copy()
    if shuffled:
        random.Random(seed).shuffle(data)
    return data * 5


def first(text):
    match = re.match(r"\s*([a-z]+)(?=[\s.,;:!?_])", text.lower())
    return match[1] if match else ""


def evaluate(model, tok, group):
    import torch

    def encode(s):
        return tok.encode(s, boundaries=False)

    def likelihood(prefix, word):
        target = encode(" " + word)
        x = torch.tensor([prefix + target[:-1]])
        logits = model(x)[0][0, -len(target):].log_softmax(-1)
        return logits[torch.arange(len(target)), target].mean().item()

    result = dict(first=0, rank=0, paired=0)
    neutral = [tok.BOS] + encode("Answer:")
    prior = {w: likelihood(neutral, w) for w in group}
    for gold, questions in group.items():
        correct = 0
        for q in questions:
            prefix = [tok.BOS] + encode(q + "\nAnswer:")
            out = model.generate(torch.tensor([prefix]), max_new_tokens=18)[0, len(prefix):]
            result["first"] += first(tok.decode(out.tolist())) == gold
            scores = {w: likelihood(prefix, w) - prior[w] for w in group}
            correct += scores[gold] > max(v for w, v in scores.items() if w != gold)
        result["rank"] += correct
        result["paired"] += correct == 2
    return result


def main(path):
    import torch
    from lm_study import warm, ByteBPETokenizer
    from phoenix_model.evaluate import restore

    torch.set_num_threads(2)
    start, cpu = perf_counter(), process_time()
    with path.open("rb") as f:
        rows = read(f.read(1000001))
    text = "\n".join(r["quote"] for r in rows if r["section"] != "IV")
    if any(q.lower() in text.lower() for g in TESTS.values() for pair in g.values() for q in pair):
        raise ValueError("Question overlap")
    tok = ByteBPETokenizer.train(text)
    ids = tok.encode(text)
    if len(ids) != 13939:
        raise ValueError("Unexpected training budget")
    for seed in (37, 83):
        for shuffled in (True, False):
            with TemporaryDirectory() as tmp:
                run = Path(tmp)/"run"
                warm(stream(ids, seed, shuffled), tok, seed, run)
                with torch.no_grad():
                    model, vocab = restore(run)
                    stats = {k: evaluate(model, vocab, g) for k, g in TESTS.items()}
                    print(json.dumps(dict(seed=seed, shuffled=shuffled, **stats)))
    print(json.dumps(dict(seconds=perf_counter()-start, cpu=process_time()-cpu,
                          peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
