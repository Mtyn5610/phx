import unittest
import book_format as f
from book_closed import TESTS


class Protocol(unittest.TestCase):
    def test_split(self):
        prior = {q for g in TESTS.values() for pair in g.values() for q in pair}
        train = f.pairs("train")
        self.assertFalse(set(dict(train)) & set(dict(f.pairs("test"))))
        for q, a in f.SEEN + f.HELD:
            self.assertNotIn(q, prior | set(dict(train)))
            self.assertNotIn(a, dict(train).values())

    def test_counts(self):
        stats = f.measure([(str(i), "red") for i in range(4)],
                          lambda q: ["red","unknown","blue",None][int(q)])
        self.assertEqual(stats, dict(shape=3, exact=1, refusal=1, other=1, invalid=1))
