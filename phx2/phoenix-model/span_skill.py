"""Local experimental learned field selection, with deterministic span boundaries."""
import json
import math
import random
import re
import sys
from collections import Counter

# Project-authored lexicon, used only to construct synthetic supervision.
LEX = [
    ("city town", "destination place", "شهر مقصد", "شهرستان ناحیه"),
    ("date day", "arrival calendar", "تاریخ روز", "زمان موعد"),
    ("code identifier", "reference ticket", "کد شناسه", "مرجع شماره"),
    ("colour color", "shade hue", "رنگ فام", "طیف رنگبندی"),
    ("room hall", "suite chamber", "اتاق سالن", "تالار فضا"),
    ("price cost", "amount fee", "قیمت هزینه", "مبلغ بها"),
]
FRAMES = [
    (("Find the {}", "Return {} only", "Extract {}"), ("{} را بده", "فقط {}", "{} را پیدا کن")),
    (("Which {}?", "Report the {}"), ("{} چیست؟", "{} را بنویس")),
    (("Tell me the {}", "I need {}"), ("{} را نشان بده", "مقدار {} کدام است؟")),
]
SEPARATORS = [("=", " | "), (":", " ; "), ("=", " ؛ ")]


def records(split):
    rng = random.Random(2050+split)
    for fa in (0, 1):
        for concept in range(6):
            for i in range(96 if split == 0 else 12):
                def word(k, label):
                    return rng.choice(LEX[k][fa*2+label].split())
                query = rng.choice(FRAMES[split][fa]).format(word(concept, 0))
                others = rng.sample([k for k in range(6) if k != concept], 3)
                kind = "missing" if i%4 == 2 else "ambiguous" if i%4 == 3 else "positive"
                keys = others[:2] + ([concept] if kind == "positive" else
                                     [others[2]] if kind == "missing" else [concept, concept])
                rng.shuffle(keys)
                sep, join = SEPARATORS[split]
                parts, answer = [], None
                for j, k in enumerate(keys):
                    n = 10000*(split+1)+5000*fa+700*concept+5*i+j
                    value = str(n)
                    if fa:
                        value = value.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
                    if (i+j)%2:
                        value = (("بخش  " if fa else "Zone  ") + value)
                    parts.append(word(k, 1)+sep+value)
                    if k == concept and kind == "positive":
                        answer = value
                yield ("fa" if fa else "en"), query, join.join(parts), answer, kind


def parse(text):
    spans = []
    for part in re.finditer(r"[^|;؛]+", text):
        m = re.fullmatch(r" *([^\W\d_]+) *[:=] *([\w\u200c.-]+(?: +[\w\u200c.-]+)*) *", part[0])
        if not m:
            return []
        spans.append((m[1].casefold(), part.start()+m.start(2), part.start()+m.end(2)))
    return spans if len(spans) == 1+len(re.findall(r"[|;؛]", text)) <= 12 else []


def words(q):
    return sorted(set(re.findall(r"[^\W\d_]+", q.casefold())))


def train(seed):
    # Logistic pair classifier. Begin with one query cue, then add framing words.
    rng = random.Random(seed)
    weights = Counter()
    examples = []
    for _, q, text, gold, kind in records(0):
        if kind == "ambiguous":
            continue
        for label, start, end in parse(text):
            examples.append((words(q), label, int(text[start:end] == gold)))
    common = Counter(w for ws, _, _ in examples for w in ws)
    labels = {label for _, label, _ in examples}
    # Include all absent pairs as zero coefficients for observed vocabulary.
    for ws, _, _ in examples:
        for cue in ws:
            for label in labels:
                weights[cue, label] = 0.
    for epoch in range(16):
        rng.shuffle(examples)
        for ws, label, y in examples:
            cues = [min(ws, key=common.get)] if epoch < 4 else ws
            keys = [(w, label) for w in cues]
            z = -4 + sum(weights[k] for k in keys)
            delta = .24*(y - 1/(1+math.exp(-z)))
            for key in keys:
                weights[key] += delta
    return weights


def select(weights, query, text):
    if not query or len(query) > 160 or len(text.encode()) > 2048:
        return None
    cues = words(query)
    # Reject unknown or multiple intents, including negation and unsupported syntax.
    known = {w for w, _ in weights}
    neutral = set("which report the tell me i need what is show please give چیست را بنویس نشان بده مقدار کدام است لطفا".split())
    if set(cues)-known-neutral or not re.fullmatch(r"[^\W\d_]+(?: +[^\W\d_]+)*[?؟]?", query):
        return None
    active = [w for w in cues if any(v > 4 for (cue, _), v in weights.items() if cue == w)]
    if len(active) != 1:
        return None
    hits = []
    for label, start, end in parse(text):
        if (active[0], label) not in weights:
            return None
        score = weights[active[0], label]
        if score > 6:
            hits.append((start, end))
        elif score > 2:
            return None
    return hits[0] if len(hits) == 1 else None


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(2501)
    try:
        q, text = raw.decode().replace("\r\n", "\n").removesuffix("\n").split("\n")
        span = select(train(42), q, text) if len(raw) <= 2500 else None
    except ValueError:
        span = None
    print(json.dumps(dict(source="experimental_span" if span else "unavailable",
                          answer=text[slice(*span)] if span else None, span=span)))
    sys.exit(0 if span else 2)
