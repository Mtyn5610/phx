import json
import subprocess
import sys
import unittest

from span_skill import FRAMES, parse, records, select, train


class SpanTests(unittest.TestCase):
    def test_disjoint(self):
        values, frames, prompts = set(), set(), set()
        for split in range(3):
            for group in FRAMES[split]:
                for frame in group:
                    self.assertNotIn(frame, frames)
                    frames.add(frame)
            for _, q, text, answer, kind in records(split):
                self.assertNotIn((q,text), prompts)
                prompts.add((q,text))
                spans = [text[a:b] for _, a, b in parse(text)]
                self.assertIn(len(spans), (3,4))
                self.assertTrue(values.isdisjoint(spans))
                values.update(spans)
                if kind == "positive":
                    self.assertIn(answer, spans)

    def test_cli(self):
        for q, text, expected in [
            ("Find the city", "place=North  Bay | fee=100", "North  Bay"),
            ("کد را بده", "شماره=۰۱۲۳ ؛ مبلغ=۴۰", "۰۱۲۳"),
            ("Find the city", "place=A | destination=B", None),
            ("Find the city", "place=A || fee=1", None),
            ("Find the city", "fee=42", None),
            ("not city", "place=A", None)]:
            p = subprocess.run([sys.executable,"-S","span_skill.py"], input=(q+"\n"+text).encode(),
                               timeout=5, capture_output=True)
            self.assertEqual(p.returncode, 2 if expected is None else 0)
            self.assertEqual(json.loads(p.stdout)["answer"], expected)
