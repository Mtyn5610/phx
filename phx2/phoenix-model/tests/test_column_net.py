import unittest
import torch
import column_net as c


class Columns(unittest.TestCase):
    def test_requests(self):
        self.assertEqual(c.parse("جمع ۸ و 123 چند است؟"), ("8","123"))
        for q in c.INVALID:
            self.assertIsNone(c.parse(q))

    def test_no_repair(self):
        net = c.Column()
        with torch.no_grad():
            for p in net.parameters():
                p.zero_()
            net.out.bias[7] = 1
        self.assertEqual(c.predict(net,[("99","1")]), ["777"])

    def test_split(self):
        train, test = c.dataset()
        pairs = train + [p for group in test.values() for p in group]
        self.assertEqual(len(set(tuple(sorted(p)) for p in pairs)),len(pairs))
        self.assertEqual(max(len(a) for a,b in train),3)
        self.assertEqual(len(test),12)
        for (width,kind),group in test.items():
            self.assertEqual(len(group),64)
            for a,b in group:
                self.assertEqual(max(len(a),len(b)),width)
                self.assertEqual(c.kind(a,b),kind)
