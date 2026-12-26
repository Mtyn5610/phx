"""Offline evaluation only. No user-facing inference route."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import re
import resource
from time import perf_counter

from prose_data import samples
import span_skill


def candidates(q, text):
    for clause in re.finditer(r"[^.,،]+", text):
        for match in re.finditer(r"\d+", clause[0]):
            span = tuple(clause.start()+i for i in match.span())
            words = set(re.findall(r"[^\W\d_]+", clause[0].casefold()))
            cues = set(re.findall(r"\w+", q.casefold()))
            yield span, words, cues


def features(words, cues):
    return sorted([(w, "") for w in words]+[(w, c) for w in words for c in cues])


def train(seed):
    rng = random.Random(seed)
    weights = Counter()
    rows = []
    for _, q, text, gold, kind in samples(0):
        for span, words, cues in candidates(q, text):
            # Generator offsets 0 and 2 are the two competing mentions.
            competing = kind == "conflict" and int(text[slice(*span)]) % 4 in (0, 2)
            rows.append((features(words, cues), int(span == gold or competing)))
    for _ in range(12):
        rng.shuffle(rows)
        for keys, y in rows:
            delta = .12*(y-1/(1+math.exp(3-sum(weights[k] for k in keys))))
            for k in keys:
                weights[k] += delta

    def predict(q, text):
        hits = []
        for span, words, cues in candidates(q, text):
            z = sum(weights[k] for k in features(words, cues))-3
            if z > 2:
                hits.append(span)
            elif z > -1:
                return None
        return hits[0] if len(hits) == 1 else None
    return predict


def rule(q, text):
    negative = set("ignore outdated unconfirmed not نادیده منسوخ نشده نیست".split())
    hits = [s for s, words, cues in candidates(q, text)
            if words & cues and not words & negative]
    return hits[0] if len(hits) == 1 else None


def evaluate(predict, rows):
    scores = Counter()
    times = []
    for _, q, text, gold, kind in rows:
        start = perf_counter()
        span = predict(q, text)
        times.append((perf_counter()-start)*1000)
        if span is not None:
            a, b = span
            if not 0 <= a < b <= len(text) or not text[a:b].isdecimal():
                raise ValueError("Output outside numeric span")
        scores.update(tp=int(span == gold and gold is not None), emitted=int(span is not None),
                      exact=int(span == gold), positive=int(gold is not None),
                      abstain=int(span is None))
        if gold is None and span is not None:
            scores[kind] += 1
    scores["precision"] = scores["tp"]/max(1, scores["emitted"])
    scores["recall"] = scores["tp"]/scores["positive"]
    scores["p95"] = sorted(times)[math.ceil(.95*len(times))-1]
    return scores


def study():
    start = perf_counter()
    digest = hashlib.sha256(Path(__file__).with_name("prose_data.py").read_bytes()).hexdigest()
    if digest != "9145ca1bedf91b5fe2568483ff7714046128a0d9f6019f5496a8372a3dae6223":
        raise ValueError("Changed corpus")
    old = span_skill.train(42)
    models = [rule, lambda q,t: span_skill.select(old, q, t), train(42), train(173)]
    accepted = True
    for split in (1, 2):
        for lang in ("fa", "en"):
            rows = [r for r in samples(split) if r[0] == lang]
            results = [evaluate(m, rows) for m in models]
            print("PROSE", split, lang, json.dumps(results))
            base = max(s["exact"] for s in results[:2])
            for s in results[2:]:
                fp = s["missing"]+s["unknown"]+s["denied"]
                accepted &= (s["precision"] >= .95 and s["recall"] >= .85
                             and s["conflict"] == 0 and fp <= 1 and fp <= .02*(len(rows)-s["positive"])
                             and s["exact"] >= base+.05*len(rows) and s["p95"] < 10)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print("PROSE_RESULT", accepted and rss < 128*1024, rss, perf_counter()-start)


if __name__ == "__main__":
    study()
