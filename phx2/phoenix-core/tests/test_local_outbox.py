"""Only synthetic drafts and in-process fakes. No provider or account."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client"
sys.path.insert(0, str(CLIENT))
try:
    from agent_core.local_outbox import LocalOutbox
finally:
    sys.path.pop(0)


class OutboxTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private queue.sqlite"
        self.key = os.urandom(32)
        self.sender = Mock()
        self.sender.send.return_value = "synthetic-receipt"
        self.box = self.open(create=True)

    def open(self, **kwargs):
        return LocalOutbox(self.path, key=self.key, sender=self.sender, **kwargs)

    def draft(self, number=0):
        return self.box.create_draft("mock", "reply", "fictional-recipient", f"متن ساختگی {number}")

    def approved(self, number=0):
        return self.box.approve_draft(self.draft(number), reviewed=True)

    def test_review_send_restart_and_privacy(self):
        draft = self.draft()
        other = self.open()
        self.assertEqual(other.list_drafts(), (draft,))
        with self.assertRaises(PermissionError):
            other.approve_draft(draft)
        for field in ("target", "content", "platform", "action_type"):
            with self.assertRaises(PermissionError):
                other.approve_draft(replace(draft, **{field: "changed"}), reviewed=True)
        approved = other.approve_draft(draft, reviewed=True)
        with self.assertRaises(PermissionError):
            self.box.approve_draft(draft, reviewed=True)
        with self.assertRaises(RuntimeError):
            LocalOutbox(self.path, key=self.key).send_approved(approved, confirmed=True)
        with self.assertRaises(PermissionError):
            self.box.send_approved(approved, confirmed=1)
        with self.assertRaises(PermissionError):
            other.send_approved(replace(approved, content="changed"), confirmed=True)
        self.sender.send.assert_not_called()
        self.open().send_approved(approved, confirmed=True)
        self.sender.send.assert_called_once_with(approved, idempotency_key=draft.draft_id)
        self.assertEqual(self.open().list_drafts(), (replace(approved, status="sent"),))
        with self.assertRaises(PermissionError):
            other.send_approved(approved, confirmed=True)
        for file in self.path.parent.iterdir():
            for marker in (self.key, draft.target.encode(), draft.content.encode(), b"synthetic-receipt"):
                self.assertNotIn(marker, file.read_bytes())

    def test_late_result_and_concurrent_changes(self):
        approved = self.approved()
        started, finish = Event(), Event()

        def slow(*args, **kwargs):
            started.set()
            return "ok" if finish.wait(5) else None

        self.sender.send.side_effect = slow
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.box.send_approved, approved, confirmed=True)
            try:
                self.assertTrue(started.wait(5))
                second = self.open()
                self.assertEqual(second.list_drafts()[0].status, "outcome_unknown")
                with self.assertRaises(PermissionError):
                    second.send_approved(approved, confirmed=True)
                pending = self.draft(1)
            finally:
                finish.set()
            self.assertEqual(future.result(), "ok")
        self.assertIn(pending, second.list_drafts())
        self.sender.send.assert_called_once()

    def test_race_for_last_slot(self):
        rows = [self.approved(i) for i in range(4)]
        boxes = [self.box, self.open()]
        barrier = Barrier(2)

        def compete(index):
            barrier.wait(timeout=5)
            try:
                boxes[index].send_approved(rows[index + 2], confirmed=True)
                return True
            except RuntimeError as exc:
                self.assertIn("attempt limit", str(exc))
                return False

        with patch("agent_core.local_outbox.time.time_ns", return_value=100):
            for row in rows[:2]:
                self.box.send_approved(row, confirmed=True)
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(compete, range(2))), 1)
        self.assertEqual(self.sender.send.call_count, 3)
        self.assertEqual(sum(d.status == "approved" for d in self.open().list_drafts()), 1)

    def test_process_exit_in_sender(self):
        approved = self.approved()
        code = """
import os, sys
from agent_core.local_outbox import LocalOutbox
class Crash:
    def send(self, draft, *, idempotency_key):
        os._exit(37)
box = LocalOutbox(sys.argv[1], key=sys.stdin.buffer.read(), sender=Crash())
box.send_approved(box.list_drafts()[0], confirmed=True)
"""
        proc = subprocess.run([sys.executable, "-B", "-c", code, str(self.path)], cwd=CLIENT,
                              input=self.key, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 37)
        self.assertFalse(proc.stdout or proc.stderr)
        reopened = self.open()
        self.assertEqual(reopened.list_drafts()[0].status, "outcome_unknown")
        with self.assertRaises(PermissionError):
            reopened.send_approved(approved, confirmed=True)
        self.sender.send.assert_not_called()

    def test_persistent_budget_includes_failures(self):
        rows = [self.approved(i) for i in range(4)]
        self.sender.send.side_effect = [ValueError("private"), "", "ok", "ok"]
        with patch("agent_core.local_outbox.time.time_ns", return_value=100) as clock:
            for row in rows[:2]:
                with self.assertRaisesRegex(RuntimeError, "^Unknown outcome; do not retry$"):
                    self.open().send_approved(row, confirmed=True)
                with self.assertRaises(PermissionError):
                    self.open().send_approved(row, confirmed=True)
            clock.return_value = 99
            with self.assertRaises(RuntimeError):
                self.open().send_approved(rows[2], confirmed=True)
            clock.return_value = 101
            self.box.send_approved(rows[2], confirmed=True)
            with self.assertRaises(RuntimeError):
                self.open().send_approved(rows[3], confirmed=True)
            self.assertEqual(self.sender.send.call_count, 3)
            clock.return_value = 60_000_000_101
            self.open().send_approved(rows[3], confirmed=True)

    def test_invalid_input_key_and_damage(self):
        with self.assertRaises(ValueError):
            self.box.create_draft("mock", "post", "fictional", "x" * 10001)
        with self.assertRaises(FileExistsError):
            self.open(create=True)
        for key in (b"", os.urandom(32)):
            with self.assertRaises(ValueError):
                LocalOutbox(self.path, key=key)
        approved = self.approved()
        db = sqlite3.connect(self.path)
        try:
            db.execute("UPDATE queue SET revision=revision+1")
            db.commit()
        finally:
            db.close()
        with self.assertRaises(ValueError):
            self.box.send_approved(approved, confirmed=True)
        self.sender.send.assert_not_called()
