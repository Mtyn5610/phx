import unittest
import digit_probe as p


class Probe(unittest.TestCase):
    def test_places(self):
        self.assertEqual(p.labels(304, 129), [4,0,9,2])
        self.assertEqual(p.indices([2,3,4,8,9,10]), [4,3,10,9])

    def test_factorial(self):
        train, test = p.design()
        self.assertEqual(len(test), 48*8)
        self.assertFalse({v for a,b,*_ in train for v in (a,b)} &
                         {v for a,b,*_ in test for v in (a,b)})
        self.assertEqual(len({r[-1] for r in test}), len(test))
        pairs = {(a,b) for a,b,*_ in test}
        self.assertLess(len({a+b for a,b in pairs}), len(pairs))
