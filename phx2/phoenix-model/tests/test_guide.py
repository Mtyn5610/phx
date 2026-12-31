import json
from pathlib import Path
import subprocess
import sys
import unittest

APP = Path(__file__).resolve().parents[2]/"phoenix-app"
CLI = APP.parent/"phoenix-client/main_client.py"


class GuideTests(unittest.TestCase):
    def query(self, q):
        p = subprocess.run([sys.executable, "-B", "-S", str(CLI), "mini", "guide"],
                           input=q.encode(), timeout=5, capture_output=True)
        result = json.loads(p.stdout)
        self.assertEqual(p.returncode, 0 if result["answer"] else 2)
        self.assertEqual(result["label"], "راهنمای محلی")
        return result

    def test_shared(self):
        data = json.loads((APP/"assets/guide_v1.json").read_text(encoding="utf8"))
        for item in data["topics"]:
            self.assertTrue((APP.parents[1]/item["path"]).is_file())
        for q, target in json.loads((APP/"test/guide_cases.json").read_text(encoding="utf8")):
            result = self.query(q)
            self.assertEqual(result.get("topic", result.get("error")), target, q)
            if result["answer"]:
                topic = next(t for t in data["topics"] if t["id"] == target)
                self.assertEqual(result["path"], topic["path"])
                self.assertIn(result["answer"], (topic["fa"][1], topic["en"][1]))
        self.assertEqual(self.query("ش"*257)["error"], "invalid_input")

    def test_eval(self):
        good = emitted = positive = 0
        for q, target in json.loads((APP/"test/guide_eval.json").read_text(encoding="utf8")):
            result = self.query(q)
            positive += target != "clarify"
            emitted += bool(result["answer"])
            good += result.get("topic") == target
        print("GUIDE", good, emitted, positive)
        self.assertEqual(good, emitted)
        self.assertGreaterEqual(good/positive, .75)
