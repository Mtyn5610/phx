"""Offline dry run. Mock input is used only with disposable synthetic rows."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import evidence_data as ev
import review_batch as batch

ROOT = Path(__file__).resolve().parents[1]


class ReviewBatchTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "mock.jsonl"
        self.path = self.source.with_name("progress.json")
        self.rows = []
        for n, (lang, split) in enumerate([("fa", "train"), ("en", "dev"), ("en", "train"),
                                           ("fa", "dev"), ("en", "locked_final")]):
            self.rows.append(dict(schema=ev.VERSION, id=f"mock-{n}", group=f"scene-{n}", topic="test",
                                  author="fixture", origin="project-ai-original", language=lang, split=split,
                                  passage=f"آزمایش Test {n}", question=f"چه رنگی Color {n}?",
                                  label="insufficient", answer=None, rationale="دلیل Hidden rationale",
                                  spans=[], review={"status": "draft"}))
        self.write()

    def write(self):
        self.source.write_bytes(b"".join(ev.canonical(r) + b"\n" for r in self.rows))

    def cli(self, responses="", code=0, alias="mock-peer", consent="AGREE", options=()):
        result = subprocess.run([sys.executable, "-B", "-S", ROOT / "review_batch.py", self.source,
                                 "--progress", self.path, *options], cwd=self.path.parent,
                                input=f"{alias}\n{consent}\n{responses}", capture_output=True,
                                encoding="utf8", timeout=5)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_blind_pause_resume_and_skip(self):
        before = self.source.read_bytes()
        for reply in ("", "\n", "/pause\n"):
            text = self.cli(reply)
            self.assertNotIn("Hidden rationale", text)
            self.assertNotIn("insufficient", text)
            self.assertFalse(self.path.exists())
        self.cli("private-guess\ninvalid\n/pause\n")
        saved = self.path.read_bytes()
        self.assertNotIn(b"private-guess", saved)
        self.assertNotIn(b"rationale", saved)
        text = self.cli("guess\nconflict\nanswer\nsupported\nunknown\nskip\n")
        self.assertNotIn("mock-0", text)
        self.assertNotIn("mock-4", text)
        self.assertIn("unseen=0", text)
        self.assertIn("skip=1", text)
        text = self.cli("new\ninvalid\n")
        self.assertIn("skip=0", text)
        self.assertIn("invalid=2", self.cli(options=["--summary"]))
        self.assertEqual(before, self.source.read_bytes())
        with self.assertRaises(ValueError):
            ev.export(ev.audit(self.source), self.path.parent / "blocked")

    def test_guards(self):
        self.cli(code=2, alias="fixture")
        self.cli(code=2, consent="no")
        self.cli("guess\napproved\n", code=2)
        self.assertFalse(self.path.exists())
        with self.assertRaises(ValueError):
            batch.destination(ROOT / "notes.json", self.source)
        self.cli("guess\ninvalid\n")
        raw = self.path.read_bytes()
        self.cli(code=2, alias="another")
        self.rows[1]["question"] = "Another question?"
        self.write()
        self.cli(code=2)
        self.assertEqual(self.path.read_bytes(), raw)
        self.rows[1]["question"] = "چه رنگی Color 1?"
        self.write()
        for damaged in [raw.replace(b'"invalid"', b'"approved"'),
                        raw.replace(b'"sha256":"', b'"sha256":"x'),
                        raw.replace(b'"mock-0":', b'"mock-0":{},"mock-0":'),
                        raw.replace(b'"attested":true', b'"attested":1'),
                        b"x" * (batch.LIMIT + 1), b"{"]:
            self.path.write_bytes(damaged)
            self.cli(code=2)
            self.assertEqual(self.path.read_bytes(), damaged)

    def test_failed_replace(self):
        self.path.write_bytes(b"old")
        with patch.object(batch.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            batch.save(self.path, {}, b"old")
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertEqual(set(self.path.parent.iterdir()), {self.path, self.source})

    def test_balance_without_revealing_labels(self):
        rows = {r["id"]: r for r in ev.audit(ROOT / "evidence_v1.jsonl")}
        order = batch.order(rows, "balance-test")
        self.assertEqual(len(set(order)), 48)
        for i in range(0, 48, 4):
            self.assertEqual(len({(rows[k]["language"], rows[k]["split"]) for k in order[i:i+4]}), 4)
