import unittest
import persian_book as p


class Study(unittest.TestCase):
    def test_pin(self):
        with self.assertRaises(ValueError):
            p.pages(b'{}')

    def test_control(self):
        x = list(range(100))
        y = p.stream(x, 37, True)
        self.assertEqual(sorted(y), sorted(x*8))
        self.assertEqual(y, p.stream(x, 37, True))
        self.assertNotEqual(y, p.stream(x, 37, False))
