"""Offline duration benchmark. Run only after freezing a candidate."""
import argparse
from pathlib import Path

# Literal expected totals, independent of both implementations.
HELDOUT = (
    ("۰:۰۵ + ۰:۰۷", "0:12"), ("۱:۴۵+۲:۳۰", "4:15"),
    ("۹:۵۹ + ۰:۰۱", "10:00"), ("۲۳:۳۰ + ۱:۳۰", "25:00"),
    ("۰۰:۰۰+۰۰:۰۰", "0:00"), ("۱۲:۲۱ + ۸:۳۹", "21:00"),
    ("۱:۲۳+۲:۳۴+۳:۴۵", "7:42"), ("۰:۵۹+۰:۵۹+۰:۵۹", "2:57"),
    ("۱۲۳:۴۵ + ۹۹:۱۵", "223:00"), ("۹۹۹:۵۹+۹۹۹:۵۹", "1999:58"),
    ("۰۰۷:۰۱+۰:۰۹", "7:10"), ("۱۵:۴۴+۷:۱۲+۳:۰۴", "26:00"),
)
INVALID = ("", "1:60", "1:5", "-1:00", "12:30+", "1:00-0:30", "1:00\n2:00", "1000:00")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="Trusted local Mini run instead of rules")
    args = parser.parse_args()
    if args.run:
        import torch
        from phoenix_model.mini_chat import answer, load_mini
        torch.set_num_threads(2)
        model, tokenizer = load_mini(args.run)

        def predict(question):
            result = answer(model, tokenizer, question, "fa", 16)["answer"]
            return result.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) if result else None
    else:
        from duration import total as predict
        print("rejected", sum(predict(q) is None for q in INVALID), "/", len(INVALID))
    print("Mini" if args.run else "rule", sum(predict(q) == a for q, a in HELDOUT), "/", len(HELDOUT))
