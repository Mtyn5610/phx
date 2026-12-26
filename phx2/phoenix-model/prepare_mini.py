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


def expanded_rows():
    """Version 3: new original fixtures, with unseen values and distinct validation wording."""
    words = (
        "anchor", "basket", "candle", "desert", "engine", "feather", "garden", "harbor",
        "island", "jacket", "kettle", "lemon", "magnet", "needle", "orange", "pillow",
        "quartz", "ribbon", "saddle", "thread", "umbrella", "velvet", "whistle", "yellow",
        "zebra", "button", "copper", "drum", "eagle", "fountain", "glove", "helmet",
    )
    names = (
        "آوا", "آرمان", "باران", "بهنام", "پرنیان", "پویا", "تهمینه", "جاوید",
        "حانیه", "دریا", "رامین", "رها", "زهره", "سارا", "سپهر", "شادی",
        "صبا", "طاهر", "فرهاد", "فرناز", "کیان", "لاله", "مانی", "مینا",
        "نرگس", "نیما", "هانا", "هدی", "یاس", "یونس", "امیر", "الهام",
    )
    for i, (word, name) in enumerate(zip(words, names)):
        n = 101 + i
        parity = "فرد" if n % 2 else "زوج"
        yield "train", "fa", "v3-parity-a", (f"زوج یا فرد بودن عدد {n} را مشخص کن.", parity)
        yield "train", "fa", "v3-parity-b", (f"فقط بنویس {n} زوج است یا فرد.", parity)
        yield "train", "fa", "v3-addition", (f"حاصل جمع {n} و {i+3} را فقط به صورت عدد بنویس.", str(n+i+3))
        yield "train", "fa", "v3-name", (
            f"نام همکار تازه من {name} است.", "متوجه شدم.",
            "اسم همکار تازه‌ام را یادآوری کن.", name)
        yield "train", "en", "v3-upper-a", (f"Convert '{word}' to capital letters.", word.upper())
        yield "train", "en", "v3-upper-b", (f"Uppercase, without explanation: {word}", word.upper())
        yield "train", "en", "v3-length", (f"Count the characters in {word}. Digits only.", str(len(word)))
        yield "train", "en", "v3-memory", (
            f"The archive is named {word}.", "Noted.", "What is the archive's name?", word)
        yield "train", "code", "v3-range-a", (f"Evaluate len(range({n})) in Python.", str(n))
        yield "train", "code", "v3-range-b", (f"Python: how many items does range({n}) contain?", str(n))
        yield "train", "code", "v3-bool", (f"In Python, what is the value of {n} == {n+(i%2)}?", str(i%2 == 0))
        yield "train", "code", "v3-string", (f"Python expression '{word}'.upper() evaluates to what text?", word.upper())
    validation_words = ("acorn", "breeze", "chisel", "dolphin", "fern", "guitar", "honey", "ink")
    validation_names = ("آبتین", "بهار", "پگاه", "ترانه", "دل‌آرا", "سام", "شایان", "هستی")
    for i, (word, name) in enumerate(zip(validation_words, validation_names)):
        n = 201 + i
        yield "val", "fa", "v3-val-parity", (f"عدد {n} بر دو بخش‌پذیر است؟ پاسخ زوج یا فرد.", "فرد" if n%2 else "زوج")
        yield "val", "fa", "v3-val-name", (f"در این تمرین من با {name} کار می‌کنم.", "یاد گرفتم.", "نام همراه من؟", name)
        yield "val", "en", "v3-val-upper", (f"Rewrite {word} using only uppercase characters.", word.upper())
        yield "val", "en", "v3-val-memory", (f"Set the workspace label to {word}.", "Understood.", "Which label did I choose?", word)
        yield "val", "code", "v3-val-range", (f"How many elements are in list(range({n}))?", str(n))
        yield "val", "code", "v3-val-string", (f"Give the result of Python's str.upper('{word}').", word.upper())


def duration_examples():
    # Keep operand pairs distinct even under reordering. Reserve low left-hand
    # minute operands for validation. Held-out includes different arities.
    from datetime import timedelta
    for split, start, stop in (("train", 10, 58), ("val", 1, 5)):
        for hour in range(8):
            for minute in range(start, stop):
                other = (minute * 7 + hour) % 60
                right = 8 + (minute + hour) % 8
                value = timedelta(hours=hour + right, minutes=minute + other)
                count = value.seconds // 60
                question = f"{hour}:{minute:02d} + {right}:{other:02d}"
                yield split, "fa", "duration-" + split, (question, f"{count//60}:{count%60:02d}")


def prepare(output, version=2, *, durations=False, duration_validation=False):
    if version not in (2, 3):
        raise ValueError("Unsupported dataset version")
    records = list(rows())
    if version == 3:
        records.extend(expanded_rows())
    if durations or duration_validation:
        records.extend(row for row in duration_examples() if durations or row[0] == "val")
    parts, groups = build(records)
    metadata = {"source": f"phoenix-synthetic-v{version}", "families": groups, "files": {}}
    if durations or duration_validation:
        metadata["source"] += "+duration-v1" if durations else "+duration-val-v1"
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
    parser.add_argument("--version", type=int, choices=(2, 3), default=2)
    parser.add_argument("--durations", action="store_true")
    args = parser.parse_args()
    print(json.dumps(prepare(args.output, args.version, durations=args.durations), indent=2))
