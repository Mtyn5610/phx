"""Small opt-in encrypted local outbox. No worker, connector, or automatic retry."""
from contextlib import closing, contextmanager
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import sqlite3
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .social_manager import SocialActionDraft, SocialMediaManager, SocialSender

_MAX = 2 * 1024 * 1024
_DOMAIN = b"Phoenix/local-outbox/v1/"


class LocalOutbox:
    """A bounded authenticated snapshot makes approvals and budgets one CAS."""

    def __init__(self, path: Path, *, key: bytes, create: bool = False,
                 sender: SocialSender | None = None):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("Supply a dedicated random 32-byte key")
        self._cipher = AESGCM(key)
        self._sender = sender
        path = Path(path).absolute()
        self._uri = path.as_uri() + "?mode=rw"
        if create:
            # Never silently replace or recreate a missing attempt ledger.
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            with closing(self._connect()) as db, db:
                db.execute("CREATE TABLE queue (id INTEGER PRIMARY KEY CHECK(id=1), "
                           "revision INTEGER NOT NULL, sealed BLOB NOT NULL)")
                initial = {"store": os.urandom(16).hex(), "drafts": {}, "attempts": {}}
                db.execute("INSERT INTO queue VALUES(1,0,?)", (self._seal(0, initial),))
        with closing(self._connect()) as db:
            self._store = self._read(db)[1]["store"]

    def _connect(self):
        db = sqlite3.connect(self._uri, uri=True, timeout=5)
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX + 256)
        return db

    def _seal(self, revision, state):
        raw = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
        if len(raw) > _MAX:
            raise ValueError("Outbox full")
        nonce = os.urandom(12)
        return nonce + self._cipher.encrypt(nonce, raw, _DOMAIN + revision.to_bytes(8, "big"))

    def _read(self, db):
        row = db.execute("SELECT revision, sealed FROM queue WHERE id=1").fetchone()
        if not row or type(row[0]) is not int or row[0] < 0 or not isinstance(row[1], bytes):
            raise ValueError("Invalid outbox")
        revision, sealed = row
        if not 28 <= len(sealed) <= _MAX + 28:
            raise ValueError("Invalid outbox size")
        try:
            raw = self._cipher.decrypt(sealed[:12], sealed[12:], _DOMAIN + revision.to_bytes(8, "big"))
        except InvalidTag:
            raise ValueError("Wrong key or damaged outbox") from None
        return revision, json.loads(raw)

    @contextmanager
    def _transaction(self, *, write=False):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            revision, state = self._read(db)
            if state["store"] != self._store:
                raise ValueError("Outbox changed")
            yield state
            if write:
                changed = db.execute("UPDATE queue SET revision=?, sealed=? WHERE id=1 AND revision=?",
                                     (revision + 1, self._seal(revision + 1, state), revision))
                if changed.rowcount != 1:
                    raise RuntimeError("Outbox changed")

    def create_draft(self, platform, action_type, target, content):
        for value, limit in zip((platform, action_type, target, content), (64, 16, 500, 10000)):
            if type(value) is not str or len(value) > limit:
                raise ValueError("Invalid draft")
        # Reuse the existing normalization and immutable draft contract.
        draft = SocialMediaManager().create_draft(platform, action_type, target, content)
        with self._transaction(write=True) as state:
            drafts = state["drafts"]
            if len(drafts) >= 128 or draft.draft_id in drafts:
                raise ValueError("Outbox full or duplicate ID")
            drafts[draft.draft_id] = asdict(draft)
        return draft

    def list_drafts(self):
        with self._transaction() as state:
            return tuple(SocialActionDraft(**item) for item in state["drafts"].values())

    @staticmethod
    def _match(state, snapshot, status):
        if type(snapshot) is not SocialActionDraft:
            raise PermissionError("Exact draft required")
        item = state["drafts"].get(snapshot.draft_id)
        if not item or item["status"] != status or SocialActionDraft(**item) != snapshot:
            raise PermissionError("Stale or mismatched draft")
        return item

    def approve_draft(self, snapshot, *, reviewed=False):
        if reviewed is not True:
            raise PermissionError("Explicit review required")
        with self._transaction(write=True) as state:
            item = self._match(state, snapshot, "pending")
            item.update(approved=True, status="approved")
            return SocialActionDraft(**item)

    def send_approved(self, snapshot, *, confirmed=False):
        if confirmed is not True:
            raise PermissionError("Separate send confirmation required")
        if self._sender is None:
            raise RuntimeError("No sender configured")
        with self._transaction(write=True) as state:
            item = self._match(state, snapshot, "approved")
            key = item["draft_id"]
            attempts = state["attempts"]
            if not item["approved"] or key in attempts:
                raise PermissionError("Already attempted or not approved")
            now = time.time_ns()
            if sum(now - t < 60_000_000_000 for t in attempts.values()) >= 3 or any(
                    now < t for t in attempts.values()):
                raise RuntimeError("Local attempt limit or clock rollback")
            attempts[key] = now
            item["status"] = "outcome_unknown"

        # Commit before any callback. Even process death consumes the attempt.
        try:
            receipt = self._sender.send(snapshot, idempotency_key=key)
        except Exception:
            receipt = None
        if type(receipt) is not str or not receipt.strip():
            raise RuntimeError("Unknown outcome; do not retry")
        with self._transaction(write=True) as state:
            item = self._match(state, replace(snapshot, status="outcome_unknown"), "outcome_unknown")
            if state["attempts"].get(key) != now:
                raise RuntimeError("Attempt changed")
            item["status"] = "sent"
        return receipt
