import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import evidence_data as ev

ROOT = Path(ev.__file__).parent


def fixture():
    return dict(schema=ev.VERSION, id="test-a", author="fixture", origin="project-ai-original",
                language="en", split="train", topic="mock", group="alpha", passage="A disc spins.",
                question="What spins?", label="supported", answer="disc", rationale="Explicit subject.",
                spans=[dict(start=2, end=6, text="disc")], review={"status": "draft"})


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "rows"

    def write(self, *rows):
        self.source.write_bytes(b"".join(ev.canonical(r) + b"\n" for r in rows))

    def cli(self, name, ok=True):
        result = subprocess.run([sys.executable, ROOT / "evidence_data.py", self.source,
                                 "--export", self.source.parent / name], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        if ok:
            return json.loads(result.stdout)["dataset_sha256"]
        self.assertFalse((self.source.parent / name).exists())

    def test_drafts(self):
        rows = ev.audit(ROOT / "evidence_v1.jsonl")
        self.assertTrue({(l, t) for l in ("fa", "en") for t in ev.COUNTS} <=
                        {(r["language"], r["label"]) for r in rows if r["split"] == "train"})
        self.write(fixture())
        self.cli("blocked", False)

    def test_candidate_manifest(self):
        path = ROOT / "evidence_v1.jsonl"
        result = subprocess.check_output([sys.executable, ROOT / "evidence_data.py", path, "--fingerprints"])
        report = json.loads(result)
        self.assertEqual(report, json.loads((ROOT / "evidence_v1.audit.json").read_bytes()))
        for split in ("train", "dev"):
            for lang in ("fa", "en"):
                for label in ev.COUNTS:
                    self.assertGreaterEqual(report["matrix"][f"{split}/{lang}/{label}"], 3)

    def test_blind_review(self):
        row = fixture()
        for split, reply, status in [("train", "", 2), ("dev", "  ", 2),
                                     ("locked_final", "disc", 2), ("dev", "disc", 0)]:
            self.write(dict(row, split=split))
            before = self.source.read_bytes()
            result = subprocess.run([sys.executable, ROOT / "evidence_data.py", self.source,
                                     "--review", row["id"]], input=reply, capture_output=True, text=True)
            self.assertEqual(result.returncode, status)
            self.assertEqual(row["rationale"] in result.stdout, status == 0)
            self.assertEqual(row["label"] in result.stdout, status == 0)
            self.assertEqual(row["question"] in result.stdout, split != "locked_final")
            self.assertEqual(before, self.source.read_bytes())

    def test_invalid(self):
        for change in [dict(label="conflict"), dict(answer=None), dict(label="negation", answer=None),
                       dict(spans=[dict(start=True, end=6, text="disc")]), dict(extra=True),
                       dict(question="Contact example@example.invalid"), dict(question="Try \u202etest"),
                       dict(question="Call ۱۲۳۴۵۶۷"), dict(rationale=""), dict(split="test"),
                       dict(spans=[dict(start=1, end=6, text="disc")]), dict(review={"status": "approved"})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                ev.validate(dict(fixture(), **change))
        self.source.write_text('{"id":"a","id":"b"}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            ev.audit(self.source)

    def test_leakage(self):
        for split in ("dev", "locked_final"):
            other = dict(fixture(), id="test-b", split=split, passage="A disc rolls.", question="What rolls?")
            for change, reason in [({}, "group leakage"), (dict(question="WHAT spins!"), "duplicate question"),
                                   (dict(passage="A disc spins!"), "duplicate passage"),
                                   (dict(id="test-a"), "duplicate id")]:
                self.write(fixture(), dict(other, **change))
                with self.assertRaisesRegex(ValueError, reason):
                    ev.audit(self.source)

    def test_refusal_export_contract(self):
        for lang, expected in (("en", "unknown"), ("fa", "نامشخص")):
            with self.subTest(lang=lang):
                row = dict(fixture(), label="insufficient", spans=[], answer=None,
                           question="What is the speed?", rationale="Speed is absent.")
                if lang == "fa":
                    row.update(language=lang, passage="دیسک می‌چرخد.",
                               question="سرعت چقدر است؟", rationale="سرعت نیامده است.")
                row["review"] = dict(status="approved", reviewer="mock-peer",
                                     original_public_safe=True, sha256=ev.fingerprint(row))
                self.write(row)
                self.cli(lang)
                dest = self.source.parent / lang
                self.assertEqual(json.loads((dest / "train.jsonl").read_bytes())["turns"][-1], expected)
                self.assertEqual(json.loads((dest / "manifest.json").read_bytes())["target_format"],
                                 "short-answer-v2")

    def test_mock_review_only_in_temp(self):
        row = fixture()
        row["review"] = dict(status="approved", reviewer="mock-peer", original_public_safe=True,
                             sha256=ev.fingerprint(row))
        held = dict(fixture(), split="locked_final", id="test-c", group="beta",
                    passage="A disc floats.", question="What floats?")
        self.write(row, held)
        first = self.cli("one")
        self.write(held, row)
        self.assertEqual(first, self.cli("two"))
        for filename in ("manifest.json", "train.jsonl"):
            data = (self.source.parent / "one" / filename).read_bytes()
            self.assertEqual(data, (self.source.parent / "two" / filename).read_bytes())
            self.assertNotIn(b"floats", data)
            self.assertNotIn(b"mock-peer", data)
        self.assertEqual(json.loads(data)["turns"], ["A disc spins.\nWhat spins?", "disc"])
        row["review"]["reviewer"] = row["author"]
        with self.assertRaises(ValueError):
            ev.validate(row)
        row["review"]["reviewer"] = "mock-peer"
        row["question"] = "What is moving?"
        self.write(row)
        self.cli("stale", False)
