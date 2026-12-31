"""Fixed extraction benchmark. No saved weights."""
from collections import Counter
import json
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter
from span_skill import parse, records, select, train, words


def counting():
    counts = Counter()
    for _, q, text, gold, _ in records(0):
        for label, a, b in parse(text):
            if text[a:b] == gold:
                counts.update((cue, label) for cue in words(q))
    totals = Counter()
    for (cue, _), n in counts.items():
        totals[cue] += n

    def predict(lang, q, text):
        hits = [text[a:b] for label, a, b in parse(text)
                if any(counts[w, label] > .25 * totals[w] for w in words(q))]
        return hits[0] if len(hits) == 1 else None
    return predict


def evaluate(name, split, predict):
    passed = True
    for lang in ("fa", "en"):
        times = []
        tp = emitted = positive = correct = false = 0
        for language, q, text, gold, kind in records(split):
            if lang != language:
                continue
            start = perf_counter()
            value = predict(lang, q, text)
            times.append((perf_counter()-start)*1000)
            emitted += value is not None
            positive += gold is not None
            tp += gold is not None and value == gold
            correct += value == gold
            false += kind != "positive" and value is not None
        n = len(times)
        precision, recall = tp/max(emitted, 1), tp/positive
        latency = sorted(times)[int(.95*n)]
        passed &= precision >= .95 and recall >= .9 and correct/n >= .95 and not false and latency < 50
        print("SPAN", name, split, lang, dict(tp=tp, emitted=emitted, exact=correct,
              abstain=n-emitted, false=false, precision=round(precision,3),
              recall=round(recall,3), p95_ms=round(latency,3)), flush=True)
    return passed


def learned(weights):
    def predict(lang, q, text):
        span = select(weights, q, text)
        return text[slice(*span)] if span else None
    return predict


def study(root):
    start = perf_counter()
    models = [learned(train(seed)) for seed in (42, 173)]
    if not all(evaluate(f"span-{i}", 1, model) for i, model in enumerate(models)):
        raise RuntimeError("Development gate failed")
    results = [evaluate(f"span-{i}", 2, model) for i, model in enumerate(models)]
    print("SPAN_COST", results, perf_counter()-start, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    for split in (1, 2):
        evaluate("counts", split, counting())

    import torch
    import prepare_mini
    import prepare_v4
    from phoenix_model.mini import fit
    from phoenix_model.mini_chat import answer, load_mini
    torch.set_num_threads(2)
    for version in (3, 4):
        data = root/f"data{version}"
        if version == 3:
            prepare_mini.prepare(data, 3)
        else:
            prepare_v4.prepare(data)
        for seed in (42, 173):
            path = root/f"v{version}-{seed}"
            steps = 200 if version == 3 else {42:208, 173:215}[seed]
            fit(data, path, steps, seed=seed)
            model, tok = load_mini(path)
            def predict(lang, q, text):
                return answer(model, tok, q+"\n"+text, lang)["answer"]
            for split in (1, 2):
                evaluate(path.name, split, predict)
    print("SPAN_TOTAL", perf_counter()-start, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        study(Path(tmp))
