import hashlib
from pathlib import Path
import re
import unicodedata
import unittest

from completion_dev import items
from completion_study import qualifies
from duration_bench import HELDOUT, INVALID
from duration_final import cases
from prepare_mini import rows, expanded_rows, duration_examples


def canonical(s):
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                   for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum())


class DevelopmentTests(unittest.TestCase):
    def test_disjoint(self):
        frozen = Path(__file__).resolve().parents[1] / "completion_dev.py"
        self.assertEqual(hashlib.sha256(frozen.read_bytes()).hexdigest(),
                         "c18de74ed9562c95e6061ea3a1226c3b7fb2ee0f37544036eed40823e79e9aae")
        prompts = [q for _, _, _, turns in (*rows(), *expanded_rows(), *duration_examples())
                   for q in turns[::2]]
        prompts.extend(q for _, q, _ in cases())
        prompts.extend(q for q, _ in HELDOUT)
        prompts.extend(INVALID)
        dev = [q for _, _, q, _ in items()]
        self.assertEqual(len(set(map(canonical, dev))), 48)
        self.assertTrue(set(map(canonical, dev)).isdisjoint(map(canonical, prompts)))
        values = {int(x) for q in prompts for x in re.findall(r"\d+", q)}
        for q in dev:
            for x in re.findall(r"\d{3,}", q):
                self.assertNotIn(int(x), values)
        old_times = {tuple(map(int, pair)) for q in prompts
                     for pair in re.findall(r"(\d+):(\d+)", q)}
        for q in dev:
            for pair in re.findall(r"(\d+):(\d+)", q):
                self.assertNotIn(tuple(map(int, pair)), old_times)

    def test_familiar(self):
        from phoenix_model.answers import familiar
        old = {canonical(row["turns"][0]) for row in familiar()}
        self.assertTrue(old.isdisjoint(canonical(q) for _, _, q, _ in items()))

    def test_completion_alone_never_wins(self):
        base = {"all": {"exact": 0, "complete": 1}}
        self.assertFalse(qualifies({"all": {"exact": 0, "complete": 48}}, base, base))
