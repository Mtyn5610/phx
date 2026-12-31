import json
import struct
import unittest
import dual_portable as p


class Portable(unittest.TestCase):
    def test_domain(self):
        self.assertEqual(p.parse("از ۱۰ عدد 3 را کم کن."),(1,"10","3"))
        for s in ("What is 2 minus 4?", "Add 01 and 1.", "Add 2 and 1.\nX", "a"*101):
            with self.assertRaises(ValueError):
                p.parse(s)

    def test_schema(self):
        header = json.dumps(p.SCHEMA,separators=(",",":")).encode().ljust(440)
        raw = struct.pack("<Q",440)+header+bytes(66092)
        self.assertEqual(p.predict(p.decode(raw),(1,"90","1")), "000")
        for bad in (raw[:-1], raw+b"x",raw.replace(b"F32",b"I32"),raw.replace(b"128",b"127"),
                    raw.replace(b"512",b"516"),raw.replace(b"out.bias",b"bad.bias"),
                    raw[:-4]+struct.pack("<f",float("nan")),bytes(8)+raw[8:]):
            with self.assertRaises(ValueError):
                p.decode(bad)
        with self.assertRaises(ValueError):
            p.verify(raw)
