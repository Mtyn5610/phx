import random
import sys
import unittest
from pathlib import Path

from digit_study import audit
from prepare_mini import rows, expanded_rows, FA

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"phoenix_model"))
from tokenizer import ByteBPETokenizer
sys.path.pop(0)


def corpus():
    records = [(lang, [t.translate(FA) if lang == "fa" else t for t in turns])
               for split, lang, _, turns in (*rows(), *expanded_rows()) if split == "train"]
    random.Random(42).shuffle(records)
    lines = []
    for lang, turns in records:
        roles = ("کاربر", "دستیار") if lang == "fa" else ("User", "Assistant")
        lines.append("\n".join(f"{roles[i%2]}: {t}" for i, t in enumerate(turns)))
    return "\n".join(lines)


class DigitTests(unittest.TestCase):
    def test_lossless(self):
        text = corpus()
        for policy in ("default", "digits-v1"):
            tok = ByteBPETokenizer.train(text, digit_policy=policy)
            self.assertEqual(tok.VOCAB_SIZE, 512)
            loaded = ByteBPETokenizer.from_dict(tok.to_dict())
            stats = audit(loaded, text)
            if policy == "digits-v1":
                for key in ("latin_digits", "fa_digits", "ar_digits"):
                    self.assertEqual(stats[key]["tokens"], 10)
                    self.assertEqual(stats[key]["fragments"], 0)
                self.assertEqual(len(loaded.encode("۴٤4"*80, boundaries=False)), 240)

    def test_limits(self):
        with self.assertRaises(ValueError):
            ByteBPETokenizer.train("a", target_vocab_size=270, digit_policy="digits-v1")
