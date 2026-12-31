import unittest
import four_portable as p


class Four(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(p.parse("Divide 19 by 9."), ("divide","19","9"))
        self.assertEqual(p.parse("۱۰ ضربدر ۰ چند است؟"), ("multiply","10","0"))
        self.assertEqual(p.parse("Add 1 and 2."), (0,"1","2"))
        for q in ("Divide 4 by 0.", "۳ تقسیم بر ۰ چند است؟", "Multiply 0 by 12.",
                  "Divide 01 by 3.", "Add 2 and 3.\n", "Multiply 1 by -1.", "What is 0 minus 1?"):
            with self.assertRaises(ValueError):
                p.parse(q)

    def test_schema(self):
        for op in ("multiply", "divide"):
            head = p.header(op)
            blob = head + bytes(72268)
            p.decode(op, blob)
            for bad in (blob[:-1], blob+b'x', blob.replace(b'F32', b'I32'),
                        blob[:-4]+bytes.fromhex("0000807f")):
                with self.assertRaises(ValueError):
                    p.decode(op, bad)
