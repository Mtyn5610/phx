"""Original bilingual synthetic problems. No external input, personal records or model."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import unicodedata

from prepare_seed import FA

# Four training concepts, one validation concept, two development concepts per domain.
DOMAINS = ("units", "extract", "math", "instruction", "lesson")
UNITS = [
    ("kg", "g", 1000), ("hours", "minutes", 60), ("weeks", "days", 7),
    ("metres", "cm", 100), ("days", "hours", 24), ("litres", "ml", 1000),
    ("minutes", "seconds", 60)]
FA_UNITS = [("کیلوگرم", "گرم"), ("ساعت", "دقیقه"), ("هفته", "روز"), ("متر", "سانتی‌متر"),
            ("روز", "ساعت"), ("لیتر", "میلی‌لیتر"), ("دقیقه", "ثانیه")]
FIELDS = ["gate", "floor", "shelf", "box", "desk", "route", "room"]
FA_FIELDS = ["دروازه", "طبقه", "قفسه", "جعبه", "میز", "مسیر", "اتاق"]
LESSONS = [
    ("side of a square", "ضلع مربع", "perimeter", "محیط", 4),
    ("edge of an equilateral triangle", "ضلع مثلث متساوی‌الاضلاع", "perimeter", "محیط", 3),
    ("radius", "شعاع", "diameter", "قطر", 2),
    ("equal groups of five", "گروه پنج‌تایی", "total", "تعداد کل", 5),
    ("side of a regular hexagon", "ضلع شش‌ضلعی منتظم", "perimeter", "محیط", 6),
    ("side of a regular octagon", "ضلع هشت‌ضلعی منتظم", "perimeter", "محیط", 8),
    ("packs of twelve", "بسته دوازده‌تایی", "total", "تعداد کل", 12)]
# Each concept asks for a different operation. All expressions are generated, never executed.
OPS = [
    ("combine", "جمع کن", lambda a,b: a+b), ("subtract the second from the first", "دومی را از اولی کم کن", lambda a,b: a-b),
    ("multiply", "ضرب کن", lambda a,b: a*b), ("find the remainder of the first divided by the second", "باقیمانده تقسیم اولی بر دومی", lambda a,b: a%b),
    ("double their sum", "مجموع را دو برابر کن", lambda a,b: 2*(a+b)),
    ("find the integer quotient of the first by the second", "خارج‌قسمت صحیح اولی بر دومی", lambda a,b: a//b),
    ("triple the difference", "اختلاف را سه برابر کن", lambda a,b: 3*(a-b))]
PICKS = [("first", "اول"), ("last", "آخر"), ("largest", "بزرگ‌ترین"),
         ("smallest", "کوچک‌ترین"), ("second", "دوم"), ("third", "سوم"), ("fourth", "چهارم")]
FRAMES = [
    ("Give just the result for this record: {}", "فقط نتیجه این رکورد را بده: {}"),
    ("{} — what goes in the blank?", "{} — جای خالی چیست؟"),
    ("Complete this worksheet. {}", "این تمرین را کامل کن. {}"),
    ("{} / Return only the requested value.", "{} / فقط مقدار خواسته‌شده را برگردان."),
    ("Review this example and respond: {}", "مثال را بررسی و پاسخ را ثبت کن: {}"),
    ("For a new report, solve the following. {}", "برای گزارشی تازه این مورد را حل کن. {}"),
    ("{} — supply the missing entry for the log.", "{} — خانه خالی دفتر را پر کن.")]


def problem(domain, k, i, fa):
    # Separate ranges for all concept groups, including distractors.
    a = 100 + 100*k + i
    b = 100 + 100*k + (i+27) % 80
    if domain == "units":
        src, dst, factor = UNITS[k]
        if fa:
            src, dst = FA_UNITS[k]
        q = f"{a} {src} = ? {dst}" if i%2 else (
            f"موجودی {a} {src} است. چند {dst} داریم؟" if fa else f"Stock is {a} {src}. How many {dst}?")
        answer = str(a*factor)
    elif domain == "extract":
        field = (FA_FIELDS if fa else FIELDS)[k]
        tag, count = ("شناسه", "تعداد") if fa else ("ID", "count")
        parts = [f"{field} {a}", f"{tag} {b}", f"{count} {a+10 if i%3 else a-1 if i else a+3}"]
        random.Random(i).shuffle(parts)
        q = " / ".join(parts) + f" → {field} ?" if i%2 else (
            f"شماره {field} را از این پیام بردار: " if fa else f"Which {field} is listed? ") + ", ".join(parts)
        answer = str(a)
    elif domain == "math":
        a, b = max(a,b), min(a,b)
        if k == 5:
            b = 21 + i
        op = OPS[k][int(fa)]
        q = f"{op}: {a}, {b}" if i%2 else f"[A={a} | B={b}] → {op}"
        answer = str(OPS[k][2](a,b))
    elif domain == "instruction":
        seq = [a, b, a+9, b+5, a+17]
        random.Random(i).shuffle(seq)
        pick = PICKS[k][int(fa)]
        values = " | ".join(map(str, seq))
        q = (f"عدد {pick} را انتخاب کن: " if fa else f"Select the {pick} number: ") + values
        if i%2:
            q = f"{values} → {pick}?"
        answer = str([seq[0], seq[-1], max(seq), min(seq), *seq[1:4]][k])
    else:
        lesson = LESSONS[k]
        src, dst, factor = lesson[int(fa)], lesson[2+int(fa)], lesson[-1]
        instruction = "با یک تساوی ضرب نشان بده" if fa else "Show one multiplication equation"
        q = f"{src} = {a}. {dst}? {instruction}" if i%2 else f"{instruction}: {dst} ? ({src} = {a})"
        answer = f"{a} × {factor} = {a*factor}"
    frame = FRAMES[(k+i//2)%4 if k < 4 else k][int(fa)]
    q = frame.format(q)
    return [s.translate(FA) if fa else s for s in (q, answer)]


def key(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold().translate(FA)))


def prepare(root):
    parts = {"train": [], "val": [], "dev": []}
    manifest = dict(source="phoenix-authored-v4.1", families={}, files={})
    seen, skeletons = set(), {}
    for domain in DOMAINS:
        for k in range(7):
            split = "train" if k < 4 else "val" if k == 4 else "dev"
            family = f"{domain}-{k}"
            manifest["families"][family] = split
            for lang in ("fa", "en"):
                for i in range(80 if k < 4 else 12 if k == 4 else 6):
                    turns = problem(domain, k, i, lang == "fa")
                    prompt = key(turns[0])
                    shape = re.sub(r"\d+", "#", prompt)
                    if prompt in seen or skeletons.setdefault(shape, split) != split:
                        raise ValueError((family, i, prompt))
                    seen.add(prompt)
                    parts[split].append(dict(language=lang, family=family, turns=turns))
    # Compare distinct masked templates across partitions by word bigrams.
    grams = {}
    for shape, split in skeletons.items():
        words = shape.split()
        current = set(zip(words, words[1:]))
        for other, group in grams.items():
            if group != split and len(current & other) >= .8 * len(current | other):
                raise ValueError("Near duplicate across partitions")
        grams[frozenset(current)] = split
    root.mkdir()
    for split, rows in parts.items():
        random.Random(42).shuffle(rows)
        raw = "".join(json.dumps(r, ensure_ascii=False)+"\n" for r in rows).encode()
        (root/f"{split}.jsonl").write_bytes(raw)
        manifest["files"][split] = dict(examples=len(rows), sha256=hashlib.sha256(raw).hexdigest(),
            counts=Counter(r["family"]+"-"+r["language"] for r in rows))
    manifest["shapes"] = dict(Counter(skeletons.values()))
    (root/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    return manifest


if __name__ == "__main__":
    print(prepare(Path(sys.argv[1]))["shapes"])
