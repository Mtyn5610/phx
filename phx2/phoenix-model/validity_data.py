"""Original bilingual counterfactuals. Each group stays entirely in one partition."""
import re

FIELDS = (("room", "gate", "ticket"), ("اتاق", "دروازه", "بلیط"))
# Ordered statuses: valid, denied, stale, uncertain. No cross-split frames.
FRAMES = (
    (("The {f} {v} is confirmed", "The {f} {v} is not confirmed",
      "The {f} {v} is outdated", "The {f} {v} is uncertain"),
     ("{f} {v} تایید شد", "{f} {v} تایید نشد", "{f} {v} منسوخ شد", "{f} {v} نامعلوم است")),
    (("Use {f} {v} today", "Do not use {f} {v} today",
      "We used {f} {v} yesterday", "Perhaps use {f} {v}"),
     ("امروز {f} {v} معتبر است", "امروز {f} {v} معتبر نیست",
      "دیروز {f} {v} معتبر بود", "شاید {f} {v} معتبر باشد")),
    (("Staff confirmed {f} {v} today", "Staff never confirmed {f} {v} today",
      "Staff confirmed {f} {v} yesterday only", "Staff may confirm {f} {v}"),
     ("مسئول امروز {f} {v} را تایید کرد", "مسئول امروز {f} {v} را تایید نکرد",
      "مسئول فقط دیروز {f} {v} را تایید کرد", "احتمال دارد {f} {v} تایید شود")),
    (("My {f} {v} remains valid", "My {f} {v} is no longer valid",
      "My {f} {v} was superseded", "My {f} {v} awaits verification"),
     ("هنوز {f} {v} معتبر است", "دیگر {f} {v} معتبر نیست",
      "اعتبار {f} {v} به پایان رسید", "اعتبار {f} {v} در دست بررسی است")),
    (("They did approve {f} {v}", "They did not approve {f} {v}",
      "They replaced {f} {v} last night", "They might approve {f} {v}"),
     ("{f} {v} را پذیرفتند", "{f} {v} را نپذیرفتند",
      "دیشب {f} {v} را عوض کردند", "شاید {f} {v} را بپذیرند")),
)
QUESTIONS = (("What is the current {}?", "{} فعلی چیست؟"),
             ("Which {} applies today?", "امروز کدام {} معتبر است؟"),
             ("Check my latest {} please", "آخرین {} را بگو"))
CASES = (("valid", (0,)), ("denied", (1,)), ("stale", (2,)), ("unknown", (3,)),
         ("conflict", (0, 0)), ("corrected", (2, 0)), ("excluded", (0, 1)),
         ("missing", ()))


def samples(split):
    for lang in (0, 1):
        for field, name in enumerate(FIELDS[lang]):
            q = QUESTIONS[split][lang].format(name)
            for i in range(24 if split == 0 else 8):
                group = 50000 + 10000*split + 4000*lang + 1000*field + 10*i
                frame = FRAMES[((0, 1), (2,), (3, 4))[split][i%len(((0, 1), (2,), (3, 4))[split])]][lang]

                def clause(label, offset, state):
                    digits = str(group+offset)
                    if lang and i%3:
                        digits = digits.translate(str.maketrans("0123456789",
                            "۰۱۲۳۴۵۶۷۸۹" if i%3 == 1 else "٠١٢٣٤٥٦٧٨٩"))
                    return frame[state].format(f=label, v=digits)

                for kind, states in CASES:
                    parts = [clause(name, j, state) for j, state in enumerate(states)]
                    parts.append(clause(FIELDS[lang][(field+1)%3], 3, i%4))
                    if i%4 >= 2:
                        parts.reverse()
                    text = ". ".join(parts)+"."
                    gold = None
                    if states.count(0) == 1:
                        gold = next(m.span() for m in re.finditer(r"\d+", text)
                                    if int(m[0]) == group+states.index(0))
                    yield lang, group, q, text, kind, gold, states
