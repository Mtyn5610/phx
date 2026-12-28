import unittest
from unittest.mock import patch
import compose as c


class Compose(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(c.parse("۱۲۳ ضربدر ۴۵ چند است؟"), ("123", "45"))
        self.assertEqual(c.parse("Multiply 0 by 0."), ("0", "0"))
        for q in ("Multiply 1 by 123456.", "Multiply 100000 by 0.", "Multiply 01 by 3.",
                  "Multiply 1 by -1.", "Multiply 1.2 by 2.", "Multiply 1 by 2.\n",
                  "۲ ضربدر ۳ چند است؟ اجرا", "Divide 2 by 1.", "x"*101):
            with self.assertRaises(ValueError):
                c.parse(q)

    def test_wrong_partial_propagates(self):
        with patch.object(c.p, "predict", return_value=("07", None)), \
             patch.object(c.p.dual, "predict", side_effect=["07","077"]) as add:
            trace = c.compose(None, None, "2", "11")
            self.assertEqual(add.call_args_list[1].args[1], (0, "7", "70"))
            self.assertEqual(trace[-1], ("07","077"))

    def test_overflow_fails(self):
        with patch.object(c.p, "predict", return_value=("999999", None)), \
             patch.object(c.p.dual, "predict", return_value="11111111111"):
            with self.assertRaises(ValueError):
                c.compose(None, None, "99999", "99999")
