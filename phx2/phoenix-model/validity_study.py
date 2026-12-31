"""Research only. Classify claims before reconciling spans."""
from collections import Counter
import hashlib
import math
from pathlib import Path
import random
import re
import resource
from time import perf_counter

import prose_study
from validity_data import FIELDS, samples


def claims(q, text):
    field = next(f for labels in FIELDS for f in labels if f in q)
    for clause in re.finditer(r"[^.]+", text):
        if field not in clause[0]:
            continue
        for number in re.finditer(r"\d+", clause[0]):
            span = tuple(clause.start()+x for x in number.span())
            yield span, clause[0].strip().casefold().replace(field, "@").replace(number[0], "#")


def features(phrase):
    tokens = phrase.split()
    pairs = [" ".join(pair) for pair in zip(tokens, tokens[1:])]
    chars = ["~"+phrase[i:i+3] for i in range(len(phrase)-2)]
    return sorted(set(tokens+pairs+chars))


def train(seed):
    rng = random.Random(seed)
    weights = [Counter() for _ in range(4)]
    rows = []
    for _, group, q, text, _, _, states in samples(0):
        for (a,b), phrase in claims(q, text):
            # IDs only recover synthetic training annotations, never model features.
            rows.append((features(phrase), states[int(text[a:b])-group]))

    def scores(keys):
        return [sum(w[k] for k in keys) for w in weights]

    for _ in range(6):
        rng.shuffle(rows)
        for keys, label in rows:
            logits = scores(keys)
            exp = [math.exp(x-max(logits)) for x in logits]
            for i, w in enumerate(weights):
                delta = .04*((label == i)-exp[i]/sum(exp))
                for key in keys:
                    w[key] += delta

    def classify(phrase):
        logits = scores(features(phrase))
        best = max(logits)
        return logits.index(best) if sum(math.exp(x-best) for x in logits) <= 1.25 else 3
    return classify


def heuristic(phrase):
    tokens = set(phrase.split())
    for state, cues in [(1, "not never no نشد نیست نکرد نپذیرفتند"),
                        (2, "outdated yesterday superseded replaced منسوخ دیروز دیشب پایان"),
                        (3, "perhaps uncertain may might awaits شاید احتمال نامعلوم بررسی")]:
        if tokens.intersection(cues.split()):
            return state
    return 0


def reconcile(classify, q, text):
    valid = []
    for span, phrase in claims(q, text):
        state = classify(phrase)
        if state == 3:
            return None
        if state == 0:
            valid.append(span)
    return valid[0] if len(valid) == 1 else None


def measure(rows, predict, classify=None):
    c = Counter()
    pairs = {}
    times = []
    for _, group, q, text, kind, gold, states in rows:
        start = perf_counter()
        out = predict(q, text)
        times.append((perf_counter()-start)*1000)
        if out is not None:
            a,b = out
            if not 0 <= a < b <= len(text) or not text[a:b].isdecimal():
                raise ValueError("Invalid span")
        if classify:
            for (a,b), phrase in claims(q, text):
                c["claims"] += 1
                c["status_ok"] += classify(phrase) == states[int(text[a:b])-group]
        ok = out == gold
        if kind in ("valid", "denied"):
            pairs.setdefault(group, []).append(ok)
        if not ok and out is not None:
            c[kind] += 1
        c.update(exact=int(ok), tp=int(ok and gold is not None), positive=int(gold is not None),
                 emitted=int(out is not None), safe=int(ok and gold is None))
    c.update(pair=sum(all(v) for v in pairs.values()), p95=round(sorted(times)[math.ceil(.95*len(times))-1], 4))
    return c


def study():
    digest = hashlib.sha256(Path(__file__).with_name("validity_data.py").read_bytes()).hexdigest()
    if digest != "d2c67f79dc412b804eaa7904c46da2b0ac3fedf22938cf430ad278aad9ad6e15":
        raise ValueError("Fixture drift")
    start = perf_counter()
    seeds = (42, 173)
    old = [prose_study.train(seed) for seed in seeds]
    new = [train(seed) for seed in seeds]
    passed = True
    for split in (1, 2):
        for lang in (0, 1):
            rows = [r for r in samples(split) if r[0] == lang]
            results = [measure(rows, lambda q,t: reconcile(heuristic,q,t))]
            results.extend(measure(rows, fn) for fn in old)
            base = max(c["exact"] for c in results)
            for model in new:
                c = measure(rows, lambda q,t: reconcile(model,q,t), model)
                results.append(c)
                passed &= (c["tp"] == c["emitted"] and c["tp"] >= .9*c["positive"]
                           and c["safe"] >= .99*(len(rows)-c["positive"])
                           and c["pair"] >= .9*len(rows)/8 and c["p95"] < 10
                           and c["exact"] >= base+.05*len(rows))
            print(split, lang, [dict(c) for c in results])
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print("eligible", passed and rss < 131072, rss, perf_counter()-start)


if __name__ == "__main__":
    study()
