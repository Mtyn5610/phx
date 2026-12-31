"""Private candidate triage only. Never consumes historical or final keys."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys


def check(ok):
    if not ok:
        raise ValueError("Invalid intake")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(items):
    result = dict(items)
    check(len(result) == len(items))
    return result


def read(path, cap, pin=None):
    with Path(path).open("rb") as f:
        data = f.read(cap + 1)
    check(0 < len(data) <= cap and (pin is None or sha(data) == pin))
    return data


def span(text, bounds):
    check(type(bounds) is list and len(bounds) == 2 and all(type(x) is int for x in bounds))
    a, b = bounds
    check(0 <= a < b <= len(text))
    return text[a:b]


def meaningful(s):
    return type(s) is str and s.strip() and len(s) <= 8192


def form(data, source):
    result = dict(schema="blind-candidate-1", corpus=sha(data), source=sha(source),
                  reviewer="", independent=False, proficient=False, blind=False, items=[])
    seen = set()
    for line in data.splitlines():
        row = json.loads(line.decode(), object_pairs_hook=unique)
        check(set(row) - {"split"} == set(
            "id source source_sha256 section raw_bytes raw_sha256 excerpt answer_chars "
            "answer questions status training_eligible".split()))
        check(row.get("split", "train_candidate") == "train_candidate"
              and row["status"] == "unreviewed" and row["training_eligible"] is False
              and row["source_sha256"] == result["source"]
              and meaningful(row["source"]) and meaningful(row["section"])
              and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", row["id"]))
        raw = span(source, row["raw_bytes"])
        text = row["excerpt"]
        check(sha(raw) == row["raw_sha256"] and meaningful(text)
              and " ".join(raw.decode().split()) == text
              and meaningful(row["answer"]) and span(text, row["answer_chars"]) == row["answer"])
        qs = row["questions"]
        check(type(qs) is list and len(qs) == 3 and all(map(meaningful, qs)))
        for value in [row["id"], text, *qs]:
            key = " ".join(value.casefold().split())
            check(key not in seen)
            seen.add(key)
        for q in qs:
            result["items"].append(dict(group=row["id"], record=sha(line), excerpt=text,
                span_sha256=sha(raw), question=q, question_sha256=sha(q.encode()),
                decision="", response="", evidence=[], quote=""))
    check(0 < len(result["items"]) <= 480)
    return result


def validate(template, review):
    check(type(review) is dict and set(review) == set(template))
    for key in ("schema", "corpus", "source"):
        check(review[key] == template[key])
    check(re.fullmatch("[a-z0-9_-]{1,40}", review["reviewer"]))
    check(all(type(review[k]) is bool for k in ("independent", "proficient", "blind")))
    items = review["items"]
    check(type(items) is list and len(items) == len(template["items"]))
    for base, item in zip(template["items"], items):
        mutable = ("decision", "response", "evidence", "quote")
        check({**item, **{k: base[k] for k in mutable}} == base)
        check(item["decision"] in ("supported", "assisted", "rejected", "unsure")
              and meaningful(item["response"]) and meaningful(item["quote"])
              and span(base["excerpt"], item["evidence"]) == item["quote"])


def summary(template, a, b):
    for r in (a, b):
        validate(template, r)
    check(a["reviewer"] != b["reviewer"])
    issues = []
    counts = Counter()
    for x, y in zip(a["items"], b["items"]):
        states = [x["decision"], y["decision"]]
        counts.update(states)
        differ = any(x[k] != y[k] for k in ("response", "decision", "evidence"))
        if differ or states != ["supported"] * 2:
            issues.append(dict(group=x["group"], question=x["question_sha256"],
                               states=states, disagreement=differ))
    missing = [k for k in ("independent", "proficient", "blind") if not (a[k] and b[k])]
    return dict(summary="candidate-only", corpus=template["corpus"], counts=dict(counts),
                issues=issues, missing_attestations=missing,
                ready_for_manual_adjudication=not (issues or missing),
                historical_12="separate required gate, unchecked", training_eligible=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("draft")
    p.add_argument("trusted_sha256")
    p.add_argument("source")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--blank")
    mode.add_argument("--reviews", nargs=4, metavar=("FILE1", "PIN1", "FILE2", "PIN2"))
    args = p.parse_args()
    blank = form(read(args.draft, 2**21, args.trusted_sha256), read(args.source, 2**22))
    if args.blank:
        with open(args.blank, "x", encoding="utf8") as f:
            json.dump(blank, f, ensure_ascii=False, indent=2)
        return 0
    files = args.reviews
    report = summary(blank, *(json.loads(read(files[i], 2**24, files[i+1]).decode(),
                                         object_pairs_hook=unique) for i in (0, 2)))
    print(json.dumps(report))
    return 0 if report["ready_for_manual_adjudication"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        sys.exit("Invalid or incomplete intake; no clearance.")
