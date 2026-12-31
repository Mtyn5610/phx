import json
from pathlib import Path
import re
import tempfile
import unittest

from prepare_v4 import prepare, key, FIELDS, FA_FIELDS
from prepare_mini import rows, expanded_rows
from completion_dev import items


class CorpusTests(unittest.TestCase):
    def test_all_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"data"
            manifest = prepare(root)
            self.assertEqual(manifest, prepare(Path(tmp)/"copy"))
            prior = {key(t[0]) for s, _, _, t in (*rows(), *expanded_rows()) if s in ("train", "val")}
            prior.update(key(q) for _, _, q, _ in items())
            values = {}
            for split, n in (("train", 3200), ("val", 120), ("dev", 120)):
                self.assertEqual(manifest["files"][split]["examples"], n)
                for line in (root/f"{split}.jsonl").read_text(encoding="utf8").splitlines():
                    row = json.loads(line)
                    q, a = row["turns"]
                    self.assertNotIn(key(q), prior)
                    family, index = row["family"].split("-")
                    k = int(index)
                    nums = list(map(int, re.findall(r"\d+", q)))
                    for num in nums:
                        self.assertEqual(values.setdefault(num, split), split)
                    x = nums[0]
                    if family == "lesson":
                        factor = [4, 3, 2, 5, 6, 8, 12][k]
                        self.assertEqual(list(map(int, re.findall(r"\d+", a))), [x, factor, x*factor])
                    elif family == "units":
                        self.assertEqual(int(a), x * [1000,60,7,100,24,1000,60][k])
                    elif family == "extract":
                        field = (FA_FIELDS if row["language"] == "fa" else FIELDS)[k]
                        self.assertEqual(int(re.search(field+r" (\d+)", q)[1]), int(a))
                    elif family == "instruction":
                        self.assertEqual(int(a), [x, nums[-1], sorted(nums)[-1], sorted(nums)[0], *nums[1:4]][k])
                    else:
                        y = nums[1]
                        self.assertEqual(int(a), [x+y,x-y,x*y,divmod(x,y)[1],2*x+2*y,divmod(x,y)[0],3*x-3*y][k])
