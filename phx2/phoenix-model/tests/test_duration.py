import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from duration import total
from duration_bench import HELDOUT
from prepare_mini import prepare, duration_examples


class DurationTests(unittest.TestCase):
    def test_splits(self):
        seen = set()
        for split, _, _, (question, answer) in duration_examples():
            self.assertEqual(total(question), answer)
            key = tuple(sorted(question.split(" + ")))
            self.assertNotIn(key, seen)
            seen.add(key)
        self.assertEqual(len(seen), 416)
        for question, _ in HELDOUT:
            key = tuple(sorted(str(int(h)) + ":" + str(int(m)).zfill(2)
                               for h, m in (part.split(":") for part in question.split("+"))))
            self.assertNotIn(key, seen)

    def test_optional_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = prepare(Path(tmp)/"base", 3)
            extra = prepare(Path(tmp)/"extra", 3, durations=True)
            for name, info in base["files"].items():
                if name.startswith("heldout"):
                    self.assertEqual(info, extra["files"][name])
                else:
                    self.assertEqual(extra["files"][name]["examples"] - info["examples"],
                                     {"train": 384, "val": 32}[name])

    def test_cli(self):
        for raw, expected in [("٢:٣٠ + ۱:۴۵\n".encode(), "4:15"), (b"0:99", None),
                              (b" " * 513, None), (b"\xff", None), (b"1:00+"*32+b"1:00", None)]:
            proc = subprocess.run([sys.executable, "duration.py"], input=raw,
                                  capture_output=True, timeout=5)
            self.assertEqual(proc.returncode, 2 if expected is None else 0)
            self.assertEqual(json.loads(proc.stdout), {"engine": "duration-rule", "answer": expected})
