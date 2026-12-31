"""Frozen synthetic development prompts, never used by fit."""
from prepare_seed import FA


def items():
    for i in range(8):
        n = 731 + i
        parity = "فرد" if n % 2 else "زوج"
        yield "parity", "fa", f"برچسب زوج یا فرد برای شناسه {n} چیست؟".translate(FA), parity
        a, b = 51+i, 71+i
        q = f"دو شیفت {a}:{47-i} و {b}:26 را جمع کن. فقط ساعت:دقیقه."
        yield "duration", "fa", q.translate(FA), f"{a+b+1}:{13-i:02d}"
        k = 821 + i
        yield "range", "code", f"Only the item count please: range({k})", str(k)
        x, y = 941+i, 961+i
        question = f"دو مخزن {x} و {y} لیتر آب دارند. حجم کل را با توضیح بگو."
        reason = f"با جمع {x} و {y} به {x+y} لیتر می‌رسیم."
        yield "volume_reason", "fa", question.translate(FA), reason.translate(FA)
        z = 1101+i
        yield ("double_reason", "en", f"Explain how to double {z} by addition.",
               f"Adding {z} to itself gives {z*2}.")
        m = 1201+i
        yield ("bool_reason", "code", f"Explain Python's result for {m} < {m+20}.",
               f"True, because {m} is less than {m+20}.")
