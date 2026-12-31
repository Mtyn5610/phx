import unittest

from dual_audit import S, affine, reference, margins


class Audit(unittest.TestCase):
    def test_signed_interval(self):
        lo, hi = affine([-2*S, S], S, [(0, S), (-S, S)])
        self.assertLessEqual(lo, -2*S)
        self.assertGreaterEqual(hi, 2*S)
        self.assertLess(hi, 3*S)

    def test_transfer(self):
        self.assertEqual(reference(0, 9, 0, 1), (0, 1))
        self.assertEqual(reference(1, 0, 0, 1), (9, 1))
        self.assertEqual(reference(1, 1, 0, 1), (0, 0))

    def test_tie_and_wrong_state_fail(self):
        self.assertEqual(margins([(0, 0)]*10 + [(-9*S, -8*S)], 3, 1), (0, -61*S//4))

    def test_sigmoid_threshold_with_rational_lower_bound(self):
        from fractions import Fraction
        from math import factorial
        from dual_audit import LIMIT, EPS
        x = Fraction(LIMIT, S)
        lower = sum(x**k / factorial(k) for k in range(21))
        self.assertGreater(lower, 516)
        self.assertLess(1/(1+lower), Fraction(EPS, S))
