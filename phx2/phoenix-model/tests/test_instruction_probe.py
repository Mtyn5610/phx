import unittest
import instruction_probe as p


class Probe(unittest.TestCase):
    def test_reverse(self):
        q, spans = p.render("Subtract # from @.", "۱۲۳", "۹")
        self.assertEqual(q, "Subtract ۹ from ۱۲۳.")
        self.assertEqual(spans, ((16,19),(9,10)))
        self.assertEqual(p.baseline("Divide 101 by 3."), ("div", ((7,10),(14,15))))

    def test_split(self):
        train, test = p.data()
        self.assertFalse({r[1] for r in train} & {r[1] for r in test})
        groups = [{max(int(t[0]) for t in p.tokens(r[2]) if t[0].isdecimal()) for r in rows} for rows in (train,test)]
        self.assertFalse(groups[0] & groups[1])
        for _, _, q, op, spans in train+test:
            if op != "reject":
                self.assertTrue(all(q[a:b].isdecimal() for a,b in spans))

    def test_no_repair(self):
        self.assertEqual(p.decode("Add 1 and 2.", 1, [0,0]), ("add", ((0,3),(0,3))))
        self.assertEqual(p.decode("Add 1 and 2.", 0, [1,3]), ("reject", ()))
