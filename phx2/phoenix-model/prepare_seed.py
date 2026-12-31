"""Generate original synthetic fixtures offline. No external input or downloads."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import unicodedata

FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
FILES = ("train", "val", "heldout-fa", "heldout-en", "heldout-code")


def examples():
    # Keep every variation of a task in one partition, including follow-ups.
    for i in range(1, 13):
        a, b = 2 * i + 3, i + 2
        yield "train", "fa", "sum", (
            f"در کتابخانه {a} کتاب بود و {b} کتاب رسید. حالا چند کتاب داریم؟",
            f"با جمع {a} و {b} به {a+b} کتاب می‌رسیم.")
        yield "train", "fa", "dialogue", (
            "برای چند نفر مداد لازم داریم؟", "تعداد گروه‌ها و افراد هر گروه را بگو.",
            f"{b} گروه داریم و در هر گروه {a} نفرند. هر نفر یک مداد می‌خواهد.",
            f"تعداد مدادها برابر است با {b} ضرب در {a}، یعنی {a*b} مداد.")
        yield "train", "en", "remaining", (
            f"A shelf holds {a} boxes. We move {b} away. How many remain?",
            f"Subtract {b} from {a}. There are {a-b} boxes left.")
        yield "train", "en", "followup", (
            f"Remember the label K-{a} for this exercise.", f"The label is K-{a}.",
            "What number follows the dash?", f"The number is {a}.")
        yield "train", "code", "index", (
            f"What does print([{b}, {a}, 0][1]) display?",
            f"Python indexes start at zero. The second item is {a}.")
        yield "train", "code", "function", (
            f"Write a Python function that adds {b} to a number.",
            f"def add_offset(x):\n    return x + {b}")
        yield "val", "fa", "clock", (
            f"{b} ساعت چند دقیقه است؟", f"هر ساعت ۶۰ دقیقه است. پاسخ {60*b} دقیقه است.")
        yield "val", "en", "order", (
            f"Sort {a}, 0 and {b} in ascending order.", f"0, {b}, {a}.")
        yield "val", "code", "modulo", (
            f"Evaluate {a} % {b} in Python.", f"The remainder is {a % b}.")
        yield "heldout-fa", "fa", "division", (
            f"{a*b} مهره را به طور برابر بین {b} نفر تقسیم می‌کنیم. سهم هر نفر چیست؟",
            f"سهم هر نفر {a} مهره است.")
        yield "heldout-en", "en", "interval", (
            f"How many whole numbers are strictly between {b} and {a}?",
            f"Excluding both endpoints gives {a-b-1}.")
        yield "heldout-code", "code", "slice", (
            f"Predict [{i}, {b}, {a}][::-1] in Python.",
            f"The negative step reverses the list: [{a}, {b}, {i}].")


def build(rows):
    groups, prompts = {}, set()
    parts = {k: [] for k in FILES}
    for split, language, family, turns in rows:
        if split not in FILES or language not in {"fa", "en", "code"}:
            raise ValueError("Invalid partition or language")
        if split.startswith("heldout-") and split != "heldout-" + language:
            raise ValueError("Held-out language mismatch")
        if not family or groups.setdefault(family, split) != split:
            raise ValueError("Task family crosses partitions")
        if not turns or len(turns) % 2 or not all(t.strip() for t in turns):
            raise ValueError("Expected complete exchanges")
        if language == "fa":
            turns = tuple(t.translate(FA) for t in turns)
        # Compare user turns together to allow repeated clarification questions.
        key = " ".join(unicodedata.normalize("NFKC", " ".join(turns[::2])).casefold()
                       .translate(FA).split())
        if key in prompts:
            raise ValueError("Repeated prompt")
        prompts.add(key)
        roles = ("کاربر", "دستیار") if language == "fa" else ("User", "Assistant")
        parts[split].append("\n".join(f"{roles[j%2]}: {t}" for j, t in enumerate(turns)))
    if not all(parts.values()):
        raise ValueError("Missing partition")
    return parts, groups


def prepare(output):
    parts, groups = build(examples())
    manifest = {"source": "phoenix-synthetic-v1", "families": groups, "files": {}}
    output.mkdir(exist_ok=False)
    for name, records in parts.items():
        random.Random(42).shuffle(records)
        data = ("\n\n".join(records) + "\n").encode("utf-8")
        (output / (name + ".txt")).write_bytes(data)
        manifest["files"][name] = {"examples": len(records), "bytes": len(data),
                                   "sha256": hashlib.sha256(data).hexdigest()}
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().output), indent=2))
