import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import book_intake as m


class Intake(unittest.TestCase):
    def setUp(self):
        self.src = b"Blue dot."
        self.row = dict(id="demo", source="fixture", section="I", source_sha256=m.sha(self.src),
                        raw_bytes=[0, 9], raw_sha256=m.sha(self.src), excerpt=self.src.decode(),
                        questions=["Color?", "Hue?", "Which shade?"], answer="Blue",
                        answer_chars=[0, 4], status="unreviewed", training_eligible=False)
        self.data = json.dumps(self.row).encode()
        self.blank = m.form(self.data, self.src)
        self.a = copy.deepcopy(self.blank)
        self.a.update(reviewer="test-a", independent=True, proficient=True, blind=True)
        for x in self.a["items"]:
            x.update(decision="supported", response="Blue", evidence=[0, 4], quote="Blue")
        self.b = copy.deepcopy(self.a)
        self.b["reviewer"] = "test-b"

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            def save(name, data):
                path = Path(d, name)
                path.write_bytes(data)
                return str(path), m.sha(data)
            cmd = [sys.executable, m.__file__, *save("draft", self.data), save("src", self.src)[0]]
            path = Path(d, "blank")
            subprocess.run(cmd + ["--blank", str(path)], check=True)
            self.assertEqual(json.loads(path.read_bytes()), self.blank)
            self.assertNotIn("answer", path.read_text())
            args = cmd + ["--reviews", *save("a", json.dumps(self.a).encode()),
                          *save("b", json.dumps(self.b).encode())]
            report = json.loads(subprocess.check_output(args))
            self.assertFalse(report["training_eligible"])
            self.assertTrue(report["ready_for_manual_adjudication"])
            self.assertNotEqual(subprocess.run(args[:-1]+["bad"], capture_output=True).returncode, 0)

    def test_draft(self):
        for change in [dict(split="final"), dict(final_key="secret"), dict(answer_chars=[0,3]),
                       dict(raw_bytes=[0,10]), dict(training_eligible=True), {}]:
            with self.assertRaises(ValueError):
                m.form((b"" if change else self.data+b"\n")+json.dumps(dict(self.row, **change)).encode(), self.src)

    def test_review(self):
        for change in [dict(reviewer="test-a"), dict(items=self.b["items"][:-1]), dict(corpus="x")]:
            with self.assertRaises(ValueError):
                m.summary(self.blank, self.a, dict(self.b, **change))
        for change in [dict(evidence=[False,4]), dict(quote="x"), dict(record="x"),
                       dict(question="x"), dict(span_sha256="x"), dict(question_sha256="x")]:
            b = copy.deepcopy(self.b)
            b["items"][0].update(change)
            with self.assertRaises(ValueError):
                m.summary(self.blank, self.a, b)

    def test_disputes(self):
        for change in [dict(decision="assisted"), dict(decision="rejected"), dict(response="blue")]:
            b = copy.deepcopy(self.b)
            b["items"][0].update(change)
            report = m.summary(self.blank, self.a, b)
            self.assertTrue(report["issues"])
            self.assertFalse(report["ready_for_manual_adjudication"])
        self.assertFalse(m.summary(self.blank, self.a, dict(self.b, blind=False))[
            "ready_for_manual_adjudication"])
