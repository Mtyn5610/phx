import unittest
import torch
import relation as r


class Relation(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(r.parse("۰ 9999999999"), ("0","9999999999"))
        for q in ("-1 2","01 2","۱ ۲ ۳","2 10000000000","2 3\n","2 3.0"):
            with self.assertRaises(ValueError):
                r.parse(q)

    def test_balance(self):
        train, test, edges = r.data()
        self.assertEqual(len(set(train)), 2970)
        self.assertEqual(len(set(test)), 1728)
        self.assertFalse(set(train) & set(test+edges))
        self.assertFalse(set(edges) & set(test))
        for w in (4,6,10):
            for label in range(3):
                self.assertEqual(sum(len(a)==w and r.gold(a,b)==label for a,b in test),192)

    def test_feedback(self):
        class Fake:
            calls = 0
            def __call__(self, x):
                self.calls += 1
                return torch.stack([x[:,21],x[:,22],x[:,20]],1)
        net = Fake()
        self.assertEqual(r.predict(net,[("0","0"),("99","1")]), [0,0])
        self.assertEqual(net.calls,10)
