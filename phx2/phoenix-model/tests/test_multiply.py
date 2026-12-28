import unittest
import torch
import multiply as m


class Multiply(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(m.parse("۱۲۳ ضربدر ۹ چند است؟"), ("123", "9"))
        self.assertEqual(m.parse("Multiply 0 by 0."), ("0", "0"))
        for q in m.BAD:
            self.assertIsNone(m.parse(q))

    def test_split(self):
        train, test = m.split()
        self.assertEqual((len(set(train)), len(set(test))), (8910, 4930))
        self.assertFalse(set(train) & set(test))
        self.assertEqual(list(m.labels("99","9")), [(9,9,0,1,8),(9,9,8,9,8),(0,9,8,8,0)])

    def test_feedback_without_repair(self):
        class Fake:
            def __call__(self, x):
                y = torch.zeros(len(x), 19)
                y[:, 7] = x[:, 20]
                y[:, 3] = x[:, 28]
                y[:, 18] = 1
                return y
        self.assertEqual(m.predict(Fake(), [("99","9")]), ["337"])

    def test_weight_validation(self):
        raw = m.save(m.network().state_dict())
        m.reload(raw)
        for bad in (raw[:-1], raw+b'x', raw[:-4]+bytes.fromhex("0000807f")):
            with self.assertRaises(ValueError):
                m.reload(bad)

    def test_transition_coverage(self):
        train, test = m.split()
        observed = {t[:3] for p in train for t in m.labels(*p)}
        self.assertEqual(len(observed), 460)
        self.assertTrue(all(t[:3] in observed for p in test for t in m.labels(*p)))
