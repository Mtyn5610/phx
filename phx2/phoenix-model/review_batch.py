"""Private review notes only. No approval, export, model or network."""
import argparse
from collections import Counter
from itertools import zip_longest
import json
import os
from pathlib import Path
import sys
import tempfile

from evidence_data import VERSION, audit, canonical, digest, fingerprint, require, reveal, slug, unique

ROOT = Path(__file__).resolve().parents[2]
LIMIT = 128 * 1024
DECISIONS = ("supported", "invalid", "conflict", "skip")


def ask(prompt):
    print(prompt, end=" ", flush=True)
    line = sys.stdin.readline(514)
    require(len(line) <= 513, "input too long")
    value = line.strip()
    if not value or value == "/pause":
        raise EOFError
    return value


def destination(path, source):
    require(not str(path).startswith(("//", "\\\\")) and not path.is_symlink(), "local file required")
    path = path.resolve()
    require(path.suffix == ".json" and not path.is_relative_to(ROOT)
            and path != source.resolve() and path.parent.is_dir(), "choose a .json file outside checkout")
    return path


def read(path):
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_nlink == 1, "regular private file required")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, "progress too large")
    return data


def save(path, state, previous):
    data = canonical(state) + b"\n"
    require(len(data) <= LIMIT, "progress too large")
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / "notes"
        with tmp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.chmod(0o600)
        require(not path.is_symlink() and read(path) == previous, "progress changed, reopen")
        os.replace(tmp, path)
    return data


def load(raw, header, rows):
    if raw is None:
        return dict(header, results={})
    try:
        state = json.loads(raw.decode(), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("invalid progress JSON") from None
    require(isinstance(state, dict) and set(state) == set(header) | {"results"}
            and all(type(state[k]) is type(v) and state[k] == v for k, v in header.items()),
            "wrong reviewer, dataset or format")
    results = state["results"]
    require(isinstance(results, dict), "invalid results")
    for name, item in results.items():
        require(name in rows and isinstance(item, dict) and set(item) == {"sha256", "decision"}
                and item["sha256"] == fingerprint(rows[name]) and item["decision"] in DECISIONS,
                "invalid decision or stale fingerprint")
    return state


def order(rows, alias):
    # Stratify by language and split only. Never order by proposed answer or label.
    groups = []
    for lang in ("fa", "en"):
        for split in ("train", "dev"):
            ids = [k for k, row in rows.items() if (row["language"], row["split"]) == (lang, split)]
            groups.append(sorted(ids, key=lambda k: digest([alias, k])))
    return [k for block in zip_longest(*groups) for k in block if k is not None]


def summary(rows, results):
    counts = Counter(r["decision"] for r in results.values())
    print(f"Personal notes only | unseen={len(rows)-len(results)} | total={len(rows)}",
          *(f"{k}={counts[k]}" for k in DECISIONS))


def run(args):
    path = destination(args.progress, args.source)
    data = audit(args.source)
    require(len(data) <= 512, "review set too large")
    rows = {r["id"]: r for r in data if r["split"] in ("train", "dev")
            and r["review"]["status"] == "draft"}
    require(rows, "no eligible drafts")
    alias = ask("نام مستعار غیرشخصی / Reviewer alias:")
    slug(alias)
    require(all(alias != r["author"] for r in rows.values()), "independent reviewer required")
    print("یادداشت شخصی، بدون تأیید رسمی. بازبین انسانی مستقل هستم و اطلاعات شخصی وارد نمی‌کنم.")
    require(ask("Independent human, no personal data. Type AGREE:") == "AGREE", "attestation required")
    header = dict(format="personal-notes-v1", schema=VERSION, dataset=digest(data),
                  reviewer=alias, attested=True)
    raw = read(path)
    state = load(raw, header, rows)
    results = state["results"]
    summary(rows, results)
    if args.summary:
        return
    ids = order(rows, alias)
    queue = [k for k in ids if k not in results] + [
        k for k in ids if k in results and results[k]["decision"] == "skip"]
    try:
        for name in queue[:4]:
            row = rows[name]
            print(name, row["language"], row["origin"], row["author"])
            print(row["passage"], row["question"], sep="\n")
            ask("پاسخ یا دلیل امتناع / Answer or abstention reason (/pause):")
            reveal(row)
            print("منشأ، حریم خصوصی، محدودهٔ شاهد و ابهام معنایی را بررسی کنید.")
            choice = ask("supported / invalid / conflict / skip:")
            require(choice in DECISIONS, "unknown decision")
            results[name] = dict(sha256=fingerprint(row), decision=choice)
            raw = save(path, state, raw)
            print("Saved personal note", name)
    except (EOFError, KeyboardInterrupt):
        print("Paused")
    summary(rows, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--progress", required=True, type=Path)
    parser.add_argument("--summary", action="store_true")
    try:
        run(parser.parse_args())
    except (EOFError, KeyboardInterrupt):
        print("Paused")
    except (OSError, RecursionError, UnicodeError):
        parser.error("cannot read or save private notes")
    except ValueError as exc:
        parser.error(str(exc))
