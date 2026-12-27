"""Offline evidence-v1 review gate. Never opens any benchmark or trains a model."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import unicodedata

from prepare_v4 import key

VERSION = "evidence-v1"
# Explicit whole-reply abstention used by the existing brief-answer instruction.
ABSTAIN = {"fa": "نامشخص", "en": "unknown"}
COUNTS = {"supported": 1, "insufficient": 0, "conflict": 2, "negation": 1}
FIELDS = set("schema id author origin topic group split language passage question label answer rationale spans review".split())
UNSAFE = re.compile(r"@|://|www\.|(?:\d[ .()+-]*){7}|[\w-]{32,}|password|secret|api[_ -]?key|bearer|token|گذرواژه|رمز", re.I)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate JSON field")
    return dict(pairs)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(obj):
    return sha256(canonical(obj)).hexdigest()


def fingerprint(row):
    return digest({k: v for k, v in row.items() if k != "review"})


def norm(text):
    return key(text.replace("‌", "").translate(str.maketrans("يك٠١٢٣٤٥٦٧٨٩", "یک0123456789")))


def slug(value):
    require(isinstance(value, str) and not UNSAFE.search(value) and re.fullmatch("[a-z][a-z0-9-]{1,30}", value), "invalid slug")


def validate(row):
    require(isinstance(row, dict) and set(row) == FIELDS and row["schema"] == VERSION, "schema")
    for field in ("id", "author", "topic", "group"):
        slug(row[field])
    require(row["origin"] in ("project-ai-original", "project-human-original"), "origin")
    require(row["split"] in ("train", "dev", "locked_final"), "split")
    lang = row["language"]
    require(lang in ("fa", "en"), "language")
    for field, limit in (("passage", 500), ("question", 160), ("rationale", 240)):
        s = row[field]
        require(isinstance(s, str) and 0 < len(s) <= limit and s == s.strip()
                and re.search("[آ-ی]" if lang == "fa" else "[a-zA-Z]", s)
                and all(c == "‌" or not unicodedata.category(c).startswith("C") for c in s)
                and not UNSAFE.search(unicodedata.normalize("NFKC", s).replace("‌", "")), "unsafe or invalid text")
    label, spans = row["label"], row["spans"]
    require(isinstance(label, str) and label in COUNTS and isinstance(spans, list)
            and len(spans) == COUNTS[label], "label/span count")
    end = 0
    values = set()
    for span in spans:
        require(isinstance(span, dict) and set(span) == {"start", "end", "text"}, "span schema")
        a, b, s = span["start"], span["end"], span["text"]
        require(type(a) is type(b) is int and end <= a < b <= len(row["passage"])
                and row["passage"][a:b] == s and s.strip() == s and norm(s)
                and norm(s) not in values, "invalid or repeated span")
        values.add(norm(s))
        end = b
    require(row["answer"] == (spans[0]["text"] if label == "supported" else None), "answer mismatch")
    if label == "negation":
        require(re.search(r"\b(no|not|never|نیست|نشد|ندارد|نبود|نکرد)\b", norm(spans[0]["text"])), "negative cue")
    review = row["review"]
    require(isinstance(review, dict), "review")
    if review in ({"status": "draft"}, {"status": "rejected"}):
        return
    require(set(review) == {"status", "reviewer", "sha256", "original_public_safe"}
            and review["status"] == "approved" and review["original_public_safe"] is True
            and review["sha256"] == fingerprint(row), "missing clearance or stale approval")
    slug(review["reviewer"])
    require(review["reviewer"] != row["author"], "self approval")


def audit(path):
    require(path.stat().st_size <= 8_000_000, "file too large")
    seen, groups, rows = set(), {}, []
    for i, line in enumerate(path.read_bytes().splitlines(), 1):
        try:
            require(len(line) <= 12000, "line too long")
            row = json.loads(line.decode(), object_pairs_hook=unique)
            validate(row)
            for field in ("id", "passage", "question"):
                marker = field, norm(row[field])
                require(marker not in seen, "duplicate " + field)
                seen.add(marker)
            require(groups.setdefault(row["group"], row["split"]) == row["split"], "group leakage")
            rows.append(row)
        except (ValueError, RecursionError) as exc:
            reason = str(exc) if type(exc) is ValueError else "invalid JSON or encoding"
            raise ValueError(f"line {i}: {reason}") from None
    require(rows, "empty dataset")
    return sorted(rows, key=lambda r: r["id"])


def export(rows, dest):
    train = [r for r in rows if r["split"] == "train"]
    require(train and all(r["review"]["status"] == "approved" for r in train), "all train rows need approval")
    require(not dest.exists() and not dest.is_symlink(), "choose a fresh directory")
    data = bytearray()
    for r in train:
        fallback = ABSTAIN[r["language"]]
        data.extend(canonical({"language": r["language"], "family": r["group"],
                               "turns": [r["passage"] + "\n" + r["question"], r["answer"] or fallback]}) + b"\n")
    manifest = {"schema": VERSION, "target_format": "short-answer-v2",
                "train_source_sha256": digest(train),
                "families": {r["group"]: "train" for r in train},
                "files": {"train": {"examples": len(train), "sha256": sha256(data).hexdigest()}}}
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / "bundle"
        folder.mkdir(mode=0o700)
        (folder / "train.jsonl").write_bytes(data)
        (folder / "manifest.json").write_bytes(canonical(manifest) + b"\n")
        folder.rename(dest)


def reveal(row):
    print("Draft comparison / مقایسه", fingerprint(row))
    print(json.dumps({k: row[k] for k in ("label", "answer", "spans", "rationale", "review")},
                     ensure_ascii=False, indent=2))


def review(rows, identifier):
    row = next((r for r in rows if r["id"] == identifier and r["split"] in ("train", "dev")), None)
    require(row is not None, "unknown or restricted record")
    print(identifier, row["language"], row["origin"], row["author"])
    print(row["passage"])
    print(row["question"])
    try:
        response = input("پاسخ یا علت امتناع / Answer or reason to abstain: ")
    except (EOFError, KeyboardInterrupt):
        raise ValueError("review cancelled") from None
    require(response.strip(), "response required")
    reveal(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--export", type=Path)
    mode.add_argument("--review", metavar="ID", help="blind first pass, no writes")
    parser.add_argument("--fingerprints", action="store_true")
    args = parser.parse_args()
    try:
        rows = audit(args.source)
        if args.review is not None:
            return review(rows, args.review)
        report = {"matrix": Counter("/".join((r["split"], r["language"], r["label"])) for r in rows),
                  "schema": VERSION, "dataset_sha256": digest(rows), "records": len(rows),
                  "review": Counter(r["review"]["status"] for r in rows),
                  "coverage": Counter("/".join(r[k] for k in ("split", "language", "topic", "label")) for r in rows)}
        if args.fingerprints:
            report["fingerprints"] = {r["id"]: fingerprint(r) for r in rows}
        if args.export:
            export(rows, args.export)
        print(json.dumps(report, sort_keys=True, indent=2))
    except ValueError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("cannot read source or write bundle")


if __name__ == "__main__":
    main()
