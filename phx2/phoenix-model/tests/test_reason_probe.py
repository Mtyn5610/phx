import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

import reason_probe as probe


class Contrast(unittest.TestCase):
    def setUp(self):
        self.rows = probe.cases()
        self.outputs = [dict(id=k, status="complete", answer=v["answer"], reason=v["label"])
                        for k, v in self.rows.items()]

    def run_cli(self, *args, rows=()):
        return subprocess.run([sys.executable, "-B", "-S", str(Path(probe.__file__)), *args],
                              input="".join(json.dumps(r)+"\n" for r in rows),
                              capture_output=True, text=True, timeout=5)

    def test_blind_roundtrip(self):
        prompts = list(map(json.loads, self.run_cli("--prompts").stdout.splitlines()))
        self.assertEqual([p["id"] for p in prompts], sorted(self.rows))
        self.assertEqual(len(prompts), 16)
        for p in prompts:
            self.assertEqual(set(p), {"id","language","passage","question"})
            row = self.rows[p["id"]]
            if row["label"] == "supported":
                self.assertIn(row["answer"], p["passage"])
        result = json.loads(self.run_cli("--score", rows=self.outputs[::-1]).stdout)
        for lang in ("en","fa"):
            self.assertEqual(result[lang]["groups_correct"], 2)
            self.assertEqual(result[lang]["joint"], 8)

    def test_collision(self):
        for fixed, expected in [(None,2), ("insufficient",4)]:
            for r in self.outputs:
                if self.rows[r["id"]]["label"] != "supported":
                    r["reason"] = fixed
            for result in probe.score(self.outputs).values():
                self.assertEqual(result["exact"],8)
                self.assertEqual(result["joint"],expected)
                self.assertEqual(result["groups_correct"],0)

    def test_errors(self):
        for r in self.outputs:
            label = self.rows[r["id"]]["label"]
            if label == "supported":
                r["answer"] = probe.ABSTAIN[self.rows[r["id"]]["language"]]
            elif label == "conflict":
                r["answer"] = "guess"
            else:
                r["status"] = "invalid"
        for result in probe.score(self.outputs).values():
            self.assertEqual([result[k] for k in ("false_refusal","noncanonical_no_answer","incomplete","joint")],
                             [2,2,4,0])

    def test_bad_batch(self):
        for rows in (self.outputs[:-1], self.outputs[:-1]+self.outputs[:1],
                     [dict(self.outputs[0], reason="bogus")]+self.outputs[1:]):
            result = self.run_cli("--score", rows=rows)
            self.assertEqual(result.returncode,2)
            self.assertFalse(result.stdout)

    @unittest.skipUnless(importlib.util.find_spec("torch"), "reading stack optional")
    def test_existing_reader_cannot_distinguish_wrong_reasons(self):
        from reading_study import grade
        for reply in self.outputs:
            row = self.rows[reply["id"]]
            if row["label"] != "supported":
                reply["reason"] = "insufficient"
                self.assertTrue(grade(row["language"], "?", reply)["abstain"])
        self.assertEqual(sum(c["joint"] for c in probe.score(self.outputs).values()), 8)

    def test_noncanonical_refusals_are_not_semantic_claims(self):
        variants = {"fa": "معلوم نیست", "en": "cannot tell"}
        for r in self.outputs:
            row = self.rows[r["id"]]
            if row["label"] != "supported":
                r["answer"] = variants[row["language"]]
        for lang, result in probe.score(self.outputs).items():
            with self.subTest(lang=lang):
                self.assertNotIn("unsupported", result)
                self.assertEqual(result["noncanonical_no_answer"], 6)
                self.assertEqual((result["exact"], result["joint"]), (2, 2))

    def test_blind_baseline(self):
        ids = [(k, row["language"]) for k, row in self.rows.items()]
        outputs = probe.always_abstain(ids)
        self.assertEqual(outputs, [dict(id=k, answer=probe.ABSTAIN[lang], status="complete")
                                   for k, lang in ids])
        results = json.loads(self.run_cli("--baseline").stdout)
        self.assertEqual(results, probe.score(outputs))
        for lang in ("fa", "en"):
            self.assertEqual([results[lang][key] for key in
                              ("n", "exact", "joint", "false_refusal", "groups_correct")],
                             [8, 6, 0, 2, 0])
