import re
import unittest
from validity_data import samples, FRAMES
from validity_study import reconcile, features


class ValidityTests(unittest.TestCase):
    def test_group_separation(self):
        seen, prompts, shapes = set(), set(), set()
        for split in range(3):
            numbers, questions, patterns = set(), set(), set()
            groups = {}
            for _, group, q, text, kind, gold, states in samples(split):
                groups.setdefault(group, set()).add(kind)
                questions.add(q)
                patterns.add(re.sub(r"\d+", "#", text))
                numbers.update(map(int, re.findall(r"\d+", text)))
                self.assertEqual(gold is not None, states.count(0)==1)
                if gold:
                    self.assertEqual(int(text[slice(*gold)]), group+states.index(0))
            self.assertTrue(all(len(v)==8 for v in groups.values()))
            for old, new in ((seen,numbers),(prompts,questions),(shapes,patterns)):
                self.assertTrue(old.isdisjoint(new))
                old.update(new)

    def test_reconciliation(self):
        q = "room"
        text = "room ۰۱۲. room ۵۴۶."
        self.assertIsNone(reconcile(lambda _: 0, q, text))
        self.assertIsNone(reconcile(lambda _: 3, q, text))
        self.assertNotEqual(features("not valid"), features("valid not"))
