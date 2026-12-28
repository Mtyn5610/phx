import unittest
import book_closed as c


class Closed(unittest.TestCase):
    def test_control(self):
        ids = list(range(20))
        control = c.stream(ids, 37, True)
        self.assertEqual(sorted(control), sorted(c.stream(ids, 37, False)))
        self.assertEqual(control, c.stream(ids, 37, True))
        self.assertNotEqual(control, ids * 5)
        self.assertEqual(ids, list(range(20)))

    def test_blind(self):
        seen = set()
        for group in c.TESTS.values():
            self.assertEqual(len(group), 4)
            for word, questions in group.items():
                self.assertEqual(len(questions), 2)
                for q in questions:
                    self.assertNotIn(word, q.lower().split())
                    self.assertNotIn(q, seen)
                    seen.add(q)
        self.assertEqual(len(seen), 16)

    def test_whole_word(self):
        self.assertEqual(c.first("  product. More"), "product")
        self.assertNotEqual(c.first(" products "), "product")
        self.assertFalse(c.first(" product"))
