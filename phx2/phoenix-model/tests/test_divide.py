import unittest
import torch
import divide as d


class Divide(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(d.parse("۱۰۱ تقسیم بر ۹ چند است؟"), ("101", "9"))
        self.assertEqual(d.parse("Divide 0 by 1."), ("0", "1"))
        for q in d.BAD:
            self.assertIsNone(d.parse(q))

    def test_split(self):
        train, test = d.split()
        self.assertEqual((len(set(train)), len(set(test))), (7920, 4536))
        self.assertFalse(set(train) & set(test))
        self.assertEqual(list(d.labels("101", "9")),
                         [(1,9,0,0,1), (0,9,1,1,1), (1,9,1,1,2)])

    def test_order_feedback_no_repair(self):
        class Fake:
            def __call__(self, x):
                y = torch.zeros(len(x), 19)
                y[:, 7] = x[:, 20]
                y[:, 3] = x[:, 28]
                y[:, 18] = x[:, 1]
                y[:, 15] = x[:, 2]
                return y
        self.assertEqual(d.predict(Fake(), [("12","1")]), [("73", 5)])

    def test_reject_wrong_model(self):
        with self.assertRaises(ValueError):
            d.reload(d.save(d.m.network().state_dict()))
