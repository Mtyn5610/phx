import unittest
import carry_study as c


class Carry(unittest.TestCase):
    def test_trace(self):
        self.assertEqual(c.trace(58, 42), "01,01=100")
        self.assertEqual(c.trace(23, 15), "80,30=38")
        for a in range(10,100):
            out = c.trace(a, 98)
            self.assertEqual(c.parse(out, True), str(a+98))

    def test_no_repair(self):
        self.assertEqual(c.parse("01,01=101", True), "101")
        for s in ["01,02=100", "01,01=0100", "100", "01,01=100\n", None]:
            self.assertIsNone(c.parse(s, True))
        self.assertIsNone(c.parse("01,01=100", False))

    def test_split(self):
        groups = c.groups()
        seen = set()
        for split, rows in groups.items():
            values = {v for a,b,*_ in rows for v in (a,b)}
            self.assertFalse(values & seen)
            seen |= values
            self.assertEqual(len(rows),len({tuple(sorted(r[:2])) for r in rows}))
        self.assertEqual(len(groups["test"]), 48)
