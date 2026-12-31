"""Sum elapsed H:MM durations from stdin, including totals over 24 hours."""
import json
import re
import sys

LIMIT = 512
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def total(text):
    if len(text) > LIMIT:
        return None
    parts = text.translate(DIGITS).split("+")
    if len(parts) > 32:
        return None
    minutes = 0
    for part in parts:
        match = re.fullmatch(r" *([0-9]{1,3}):([0-5][0-9]) *", part)
        if not match:
            return None
        hours, remainder = map(int, match.groups())
        minutes += hours * 60 + remainder
    return f"{minutes // 60}:{minutes % 60:02d}"


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(LIMIT + 1)
    try:
        answer = total(raw.decode().removesuffix("\n")) if len(raw) <= LIMIT else None
    except UnicodeDecodeError:
        answer = None
    print(json.dumps({"engine": "duration-rule", "answer": answer}))
    sys.exit(2 if answer is None else 0)
