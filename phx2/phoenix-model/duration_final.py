"""Frozen final-v1. Never import from preparation, training or selection."""
from prepare_seed import FA

# Separate operands for symbolic and natural-language tests, handwritten totals.
CASES = (
    ("symbolic", "16:06+17:08", "33:14"),
    ("symbolic", "18:58 + 20:07", "39:05"),
    ("symbolic", "19:55+21:05", "41:00"),
    ("symbolic", "22:48 + 23:37", "46:25"),
    ("symbolic", "24:18+25:26", "49:44"),
    ("symbolic", "26:39 + 27:51", "54:30"),
    ("worded", "28:06 + 29:27", "57:33"),
    ("worded", "30:43 + 31:29", "62:12"),
    ("worded", "32:54 + 33:06", "66:00"),
    ("worded", "34:17 + 35:16", "69:33"),
    ("worded", "36:52 + 37:42", "74:34"),
    ("worded", "38:28 + 39:13", "77:41"),
)
TEMPLATES = ("جمع مدت‌ها به شکل ساعت:دقیقه چقدر است؟ {}",
             "فقط زمان کل را به صورت ساعت:دقیقه بنویس. {}")


def cases():
    for i, (group, expression, expected) in enumerate(CASES):
        text = expression if group == "symbolic" else TEMPLATES[i % 2].format(expression)
        yield group, text.translate(FA), expected
