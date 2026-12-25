"""Reproducible, offline instruction fixtures. No input files or network."""
import argparse
import hashlib
import json
from pathlib import Path
import random

from prepare_seed import FA, build, examples


def rows():
    yield from examples()
    # Independently worded, fixed questions with short verifiable answers.
    for lang, cases in {
        "fa": [("امروز شنبه است. فردا چه روزی است؟ فقط نام روز.", "یکشنبه"),
               ("مخالف واژهٔ سرد را در یک کلمه بگو.", "گرم"),
               ("کدام وسیله برای بریدن کاغذ است؟ قیچی یا لیوان؟", "قیچی"),
               ("نام پایتخت ایران چیست؟ فقط نام شهر.", "تهران")],
        "en": [("What color is fresh snow? One word.", "white"),
               ("Name the month immediately after March.", "April"),
               ("Finish the pair with one word: hot and ...", "cold"),
               ("How many sides does a triangle have? Answer in digits.", "3")],
        "code": [("Which Python keyword starts a class declaration?", "class"),
                 ("What does print(not False) write?", "True"),
                 ("What does print('a,b'.split(',')[0]) write?", "a"),
                 ("Give the Python literal for the absence of a value.", "None")],
    }.items():
        for question, answer in cases:
            yield "heldout-" + lang, lang, "manual-" + lang, (question, answer)
    words = [
        ("سیب", "apple"), ("چراغ", "lamp"), ("پنجره", "window"), ("جاده", "road"),
        ("کتاب", "book"), ("ستاره", "star"), ("دریا", "sea"), ("کفش", "shoe"),
        ("پرنده", "bird"), ("درخت", "tree"), ("ابر", "cloud"), ("نان", "bread"),
        ("ماهی", "fish"), ("سنگ", "stone"), ("باران", "rain"), ("رود", "river"),
        ("قلم", "pen"), ("خانه", "house"), ("برف", "snow"), ("گل", "flower"),
        ("صندلی", "chair"), ("اسب", "horse"), ("خورشید", "sun"), ("در", "door"),
    ]
    for j, (fa, en) in enumerate(words):
        n = j + 1
        other = words[(j + 5) % len(words)][0]
        yield "train", "fa", "translate", (f"معادل انگلیسی «{fa}» چیست؟", en)
        yield "train", "fa", "last_word", (f"آخرین واژه را بنویس: {other} و {fa}", fa)
        yield "train", "fa", "track", (
            f"نام گروه ما {fa} است.", "متوجه شدم.",
            f"نام را به {other} تغییر دادیم. نام فعلی چیست؟", other)
        yield "train", "fa", "parity", (f"عدد {n} زوج است یا فرد؟", "فرد" if n % 2 else "زوج")
        yield "train", "fa", "double", (f"دو برابر {n} چند است؟ فقط عدد.", str(n*2))
        yield "train", "en", "caps", (f"Write {en} in uppercase.", en.upper())
        yield "train", "en", "length", (f"How many letters are in '{en}'? Give a number.", str(len(en)))
        yield "train", "en", "logic", (
            f"The {en} is in box B. Is it in box {'A' if n % 2 else 'B'}? Reply yes or no.",
            "no" if n % 2 else "yes")
        yield "train", "en", "memory", (
            f"Use {en} as the project name.", "Understood.",
            "Repeat only the project name.", en)
        yield "train", "en", "square", (f"Compute {n} squared. Digits only.", str(n*n))
        yield "train", "code", "range", (f"Output of print(len(range({n})))?", str(n))
        yield "train", "code", "bool", (f"Output of print({n} < 12)?", str(n < 12))
        yield "train", "code", "format", (f"Output of print('{en}'.capitalize())?", en.capitalize())
        yield "train", "code", "bug", (f"Fix the missing colon in Python:\nif x == {n}\n    pass",
                                        f"if x == {n}:\n    pass")
        yield "train", "code", "power", (f"Python expression for x raised to {n}?", f"x ** {n}")
        if j < 12:
            yield "val", "fa", "first", (f"حرف اول {fa} چیست؟", fa[0])
            yield "val", "en", "lower", (f"Lowercase this word: {en.upper()}", en)
            yield "val", "code", "tuple", (f"Output of print(type(({n},)).__name__)?", "tuple")
        else:
            yield "heldout-fa", "fa", "minimum", (
                f"کوچک‌ترین عدد بین {n+2}، {n} و {n+4} چیست؟ فقط عدد.", str(n))
            yield "heldout-en", "en", "suffix", (
                f"Give the final letter of the word {en}.", en[-1])
            yield "heldout-code", "code", "concat", (
                f"Output of print('{en}' + '!')?", en + "!")


def prepare(output):
    records = list(rows())
    parts, groups = build(records)
    metadata = {"source": "phoenix-synthetic-v2", "families": groups, "files": {}}
    output.mkdir(exist_ok=False)
    for name in parts:
        items = []
        for split, lang, family, turns in records:
            if split != name:
                continue
            if lang == "fa":
                turns = [t.translate(FA) for t in turns]
            items.append(dict(language=lang, family=family, turns=turns))
        random.Random(42).shuffle(items)
        data = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items).encode()
        (output / (name + ".jsonl")).write_bytes(data)
        metadata["files"][name] = dict(examples=len(items), sha256=hashlib.sha256(data).hexdigest())
    (output / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().output), indent=2))
