import hashlib
from pathlib import Path
import tempfile
import unittest

from compare_duration import score
from duration import total
from duration_final import CASES, cases
from prepare_mini import duration_examples, prepare


class StudyTests(unittest.TestCase):
    def test_frozen_operands(self):
        fixture = Path(__file__).resolve().parents[1] / "duration_final.py"
        self.assertEqual(hashlib.sha256(fixture.read_bytes()).hexdigest(),
                         "568658267e247479d22c58a8e59f6fad734312cd40c3aeaae221055acc8affe9")
        seen = {part.strip() for _, _, _, (text, _) in duration_examples()
                for part in text.split("+")}
        for _, expression, expected in CASES:
            self.assertEqual(total(expression), expected)
            for part in expression.split("+"):
                self.assertNotIn(part.strip(), seen)
                seen.add(part.strip())
        result = score(cases(), total)
        self.assertEqual(result["worded"], dict(exact=0, total=6, abstained=6))
        self.assertEqual(result["symbolic"], dict(exact=6, total=6, abstained=0))

    def test_shared_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = prepare(root/"original", 3)["files"]
            control = prepare(root/"control", 3, duration_validation=True)["files"]
            extra = prepare(root/"extra", 3, durations=True)["files"]
            self.assertEqual(base["train"], control["train"])
            self.assertEqual(control["val"], extra["val"])
            for key in ("heldout-fa", "heldout-en", "heldout-code"):
                self.assertEqual(base[key], control[key])
                self.assertEqual(base[key], extra[key])
