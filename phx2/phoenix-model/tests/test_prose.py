import re
import unittest
from prose_data import samples, GROUPS
from prose_study import candidates, rule


class ProseTests(unittest.TestCase):
    def test_separation(self):
        numbers, templates, prompts = set(), set(), set()
        for split, group in enumerate(GROUPS):
            for frames in group:
                for frame in frames:
                    self.assertNotIn(frame, templates)
                    templates.add(frame)
            for _, q, text, gold, kind in samples(split):
                self.assertNotIn((q, text), prompts)
                prompts.add((q, text))
                for m in re.finditer(r"\d+", text):
                    self.assertNotIn(int(m[0]), numbers)
                    numbers.add(int(m[0]))
                self.assertEqual(gold is not None, kind == "single")
                if gold:
                    self.assertIn(gold, [s for s, _, _ in candidates(q, text)])

    def test_original_digits_and_conflict(self):
        text = "اتاق ۰۴۳ را گرفتیم."
        self.assertEqual(text[slice(*rule("اتاق چیست؟", text))], "۰۴۳")
        self.assertIsNone(rule("Which room?", "Room 17, room 32."))
