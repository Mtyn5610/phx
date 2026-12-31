import unittest
import contrast_probe as c


class Contrast(unittest.TestCase):
    def test_features(self):
        self.assertEqual(c.words("۰ 0 ۹ 21"), ["<zero>", "<zero>", "<single>", "<multi>"])
        self.assertEqual(c.p.words("۰ 0 ۹ 21"), ["<num>"]*4)

    def test_groups(self):
        old, dev = c.p.data()
        train, test = c.data(old)
        self.assertEqual((len(train), len(test)), (1664,512))
        def groups(rows):
            return {r[1] for r in rows}, {max(int(t[0]) for t in c.p.tokens(r[2])
                    if t[0].isdecimal()) for r in rows}
        for a,b in zip(groups(old+dev+train), groups(test)):
            self.assertFalse(a & b)
        for a,b in zip(test[::2], test[1::2]):
            if a[5] == "order":
                self.assertNotEqual(a[4][0][0] < a[4][1][0], b[4][0][0] < b[4][1][0])
                self.assertEqual([a[2][i:j] for i,j in a[4]], [b[2][i:j] for i,j in b[4]])
            else:
                self.assertEqual(b[3], "reject")
