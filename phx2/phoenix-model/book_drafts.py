"""Private, source-bound blind review. No training or approval path."""
import argparse
import hashlib
import json
from pathlib import Path

import book_probe
import persian_book
from review_batch import ask


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def drafts():
    raw = Path(__file__).with_suffix(".jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "18d5fa2b5b33a737851c835c06cbe2aeb507ab37f2aedd59b6b173925fdbae13":
        raise ValueError("Unversioned draft change")
    return [json.loads(line) for line in raw.splitlines()]


def check(row, text):
    n = row["location"][0]
    expected = "train" if 42 <= n <= 45 or 172 <= n < 1625 else "heldout"
    if row["status"] != "draft" or row["split"] != expected or digest(text) != row["sha256"]:
        raise ValueError("Source or split mismatch")
    if len(row["questions"]) != 2 or len(set(row["questions"])) != 2:
        raise ValueError("Expected distinct questions")
    if row["kind"] == "supported":
        a, b = row["span"]
        if not 0 <= a < b <= len(text) or text[a:b] != row["answer"]:
            raise ValueError("Answer mismatch")
    elif (row["kind"] not in ("ambiguous", "insufficient")
          or row["span"] is not None or row["answer"] is not None):
        raise ValueError("Invalid refusal")


def audit(lang, path):
    with path.open("rb") as f:
        raw = f.read(1000001)
    if lang == "fa":
        persian_book.pages(raw)
        source = {r["scan_page"]: r for r in map(json.loads, raw.splitlines())}
    else:
        blocks = book_probe.read(raw)
        lines = raw.decode("utf-8-sig").splitlines()
    result = {}
    questions = set()
    for r in drafts():
        if not r["id"].startswith(lang+"-"):
            continue
        if lang == "fa":
            page, rev, a, b = r["location"]
            original = source[page]
            if rev != original["source_revision"] or not 0 <= a < b <= len(original["text"]):
                raise ValueError("Page mismatch")
            text = original["text"][a:b]
        else:
            a, b = r["location"]
            if not any(x["lines"][0] <= a <= b <= x["lines"][1] for x in blocks):
                raise ValueError("Outside selected prose")
            text = "\n".join(lines[a-1:b])
        check(r, text)
        if r["id"] in result or questions.intersection(r["questions"]):
            raise ValueError("Repeated group or prompt")
        questions.update(r["questions"])
        result[r["id"]] = r, text
    return result


def review(row, text):
    print(row["id"], row["location"], text, sep="\n")
    for question in row["questions"]:
        print(question)
        ask("Answer or explain refusal / پاسخ یا دلیل امتناع (/pause)")
    print(row["kind"], row["answer"], row["span"])
    print("Record privately / جداگانه ثبت کنید", digest(json.dumps(row, sort_keys=True)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("language", choices=("en","fa"))
    parser.add_argument("source", type=Path)
    parser.add_argument("--review")
    args = parser.parse_args()
    records = audit(args.language, args.source)
    print("Drafts:", *records)
    if args.review:
        if args.review not in records:
            parser.error("Unknown group")
        try:
            review(*records[args.review])
        except (EOFError, KeyboardInterrupt):
            print("Paused")
