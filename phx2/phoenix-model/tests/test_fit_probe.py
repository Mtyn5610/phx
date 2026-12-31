import unittest
import fit_probe as p


class FitProbe(unittest.TestCase):
    def test_cross(self):
        a,b,c,d = p.panels()
        self.assertEqual([len(g) for g in (a,b,c,d)], [512,512,64,64])
        for left,right in ((a,b),(c,d)):
            self.assertEqual([r[2:] for r in left],[r[2:] for r in right])
            self.assertFalse({r[1] for r in left} & {r[1] for r in right})
        self.assertFalse({v for r in a for v in r[2:4]} & {v for r in c for v in r[2:4]})

    def test_tiny(self):
        rows = p.small()
        self.assertEqual(len(set(a+b for a,b,*_ in rows)),16)
        for w in (2,3):
            for k in (0,1):
                self.assertEqual(sum(r[2:4]==(w,k) for r in rows),4)
