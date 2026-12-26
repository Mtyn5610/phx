"""Original fictional venue messages, with explicit slot provenance."""
import random
import re

# Each group owns both its instruction frames and clause constructions.
GROUPS = [
    (("Find the {}.", "What is the {}?", "Give me the {}."),
     ("{} را بگو.", "{} چیست؟", "{} را پیدا کن."),
     ("We booked room #", "Go through gate #", "Keep ticket #"),
     ("اتاق # را گرفتیم", "از دروازه # برو", "بلیط # را نگه دار"),
     ("The room number is #", "The gate is #", "Your ticket is #"),
     ("شماره اتاق # است", "دروازه # است", "شماره بلیط # است"),
     ("Ignore this: ", "نادیده بگیر: "), ("No update yet.", "هنوز خبری نیست.")),
    (("Which {} did they assign?", "Read back the {}."),
     ("کدام {} تعیین شد؟", "{} را از پیام بخوان."),
     ("I have reserved room # for you", "Meet us at gate #", "They issued ticket # yesterday"),
     ("برایت اتاق # رزرو کردم", "کنار دروازه # همدیگر را ببینیم", "دیروز بلیط # صادر شد"),
     ("# is the room on file", "# is the gate on the board", "# is the ticket I received"),
     ("# شماره اتاق ماست", "# شماره دروازه ورودی است", "# شماره بلیط من است"),
     ("Unconfirmed: ", "تأیید نشده: "), ("The rest is undecided.", "بقیه موارد معلوم نیست.")),
    (("Could you check my {}?", "I forgot the {}. Can you help?"),
     ("میشه {} رو چک کنی؟", "{} یادم رفته، چی بود؟"),
     ("Leave the parcel in room # please", "Staff directed us to gate #", "I still have ticket # with me"),
     ("بسته را در اتاق # بگذار", "ما را به دروازه # فرستادند", "بلیط # هنوز پیش من است"),
     ("They put us in # for the night", "Boarding starts at entrance #", "My admission slip bears number #"),
     ("برای اقامت به ما واحد # دادند", "از ورودی # سوار می‌شویم", "روی برگه پذیرش عدد # چاپ شده"),
     ("Outdated note: ", "یادداشت منسوخ: "), ("I have no other details.", "جزئیات دیگری ندارم.")),
]
LABELS = (("room", "gate", "ticket"), ("اتاق", "دروازه", "بلیط"))


def samples(split):
    group = GROUPS[split]
    rng = random.Random(948+split)
    for fa in (0, 1):
        for field, cue in enumerate(LABELS[fa]):
            for i in range(160 if split == 0 else 32):
                kind = ("single", "single", "single", "single", "missing", "unknown",
                        "conflict", "denied")[i%8]
                other = (field+1+rng.randrange(2))%3
                q = rng.choice(group[fa]).format(cue)
                n = 10000*(1+split)+fa*4000+field*1000+i*4

                def clause(k, offset):
                    digits = str(n+offset)
                    if fa and (i+offset)%3:
                        digits = digits.translate(str.maketrans("0123456789",
                            "۰۱۲۳۴۵۶۷۸۹" if (i+offset)%3 == 1 else "٠١٢٣٤٥٦٧٨٩"))
                    return rng.choice([group[2+fa], group[4+fa]])[k].replace("#", digits)

                parts = [clause(other, 1)]
                if kind != "missing":
                    phrase = clause(field, 0)
                    if kind == "unknown":
                        phrase = group[7][fa]
                    if kind == "denied":
                        phrase = group[6][fa]+phrase
                    parts.append(phrase)
                if kind == "conflict":
                    parts.append(clause(field, 2))
                if rng.randrange(2):
                    parts.append(clause(3-field-other, 3))
                rng.shuffle(parts)
                text = rng.choice([". ", "، " if fa else ", "]).join(parts)+"."
                gold = next((m.span() for m in re.finditer(r"\d+", text)
                             if int(m[0]) == n and kind == "single"), None)
                yield ("fa" if fa else "en"), q, text, gold, kind
