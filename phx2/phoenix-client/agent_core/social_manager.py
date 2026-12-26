from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from threading import RLock
import time
from typing import Protocol
import uuid


@dataclass(frozen=True)
class SocialActionDraft:
    draft_id: str
    platform: str
    action_type: str
    target: str
    content: str
    approved: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: str = "pending"


class SocialSender(Protocol):
    def send(self, draft: SocialActionDraft, *, idempotency_key: str) -> str: ...


class SocialMediaManager:
    """Prepare immutable drafts; approval and explicit send are separate actions.

    Rate limits are intentionally local to this process. A production connector
    must implement durable rate limits, idempotency and provider-specific scopes.
    """
    def __init__(self, sender: SocialSender | None = None, limit: int = 3,
                 window_seconds: int = 60) -> None:
        if limit < 1 or window_seconds < 1:
            raise ValueError("Invalid rate limit")
        self._drafts: dict[str, SocialActionDraft] = {}
        self._sent_at: dict[str, list[float]] = {}
        self._lock = RLock()
        self.sender = sender
        self.limit = limit
        self.window_seconds = window_seconds

    def create_draft(self, platform: str, action_type: str, target: str, content: str) -> SocialActionDraft:
        platform, target, content = platform.strip().lower(), target.strip(), content.strip()
        if action_type not in {"post", "reply", "email"}:
            raise ValueError("Unsupported draft action")
        if not platform or not target or not content or len(content) > 10_000 or len(target) > 500:
            raise ValueError("Invalid draft")
        draft = SocialActionDraft(uuid.uuid4().hex, platform, action_type, target, content)
        with self._lock:
            self._drafts[draft.draft_id] = draft
        return draft

    def approve_draft(self, draft_id: str, *, reviewed: bool = False) -> SocialActionDraft:
        if reviewed is not True:
            raise PermissionError("Explicit human review is required")
        with self._lock:
            draft = self._drafts[draft_id]
            if draft.status != "pending":
                raise ValueError("Draft is not awaiting approval")
            approved = replace(draft, approved=True, status="approved")
            self._drafts[draft_id] = approved
            return approved

    def list_pending(self) -> list[SocialActionDraft]:
        with self._lock:
            return [d for d in self._drafts.values() if d.status == "pending"]

    def send_approved(self, draft_id: str, *, confirmed: bool = False) -> str:
        if confirmed is not True:
            raise PermissionError("Explicit send confirmation is required")
        if self.sender is None:
            raise RuntimeError("No social/email sender configured")
        with self._lock:
            draft = self._drafts[draft_id]
            if not draft.approved or draft.status != "approved":
                raise PermissionError("Draft is not approved or already attempted")
            now = time.monotonic()
            recent = [t for t in self._sent_at.get(draft.platform, []) if now - t < self.window_seconds]
            if len(recent) >= self.limit:
                raise RuntimeError("Platform rate limit reached")
            self._sent_at[draft.platform] = recent + [now]
            self._drafts[draft_id] = replace(draft, status="sending")
        try:
            receipt = self.sender.send(draft, idempotency_key=draft_id)
            if not isinstance(receipt, str) or not receipt:
                raise RuntimeError("Missing provider receipt")
        except Exception:
            # Unknown external outcome must never be silently retried.
            with self._lock:
                self._drafts[draft_id] = replace(draft, status="outcome_unknown")
            raise
        with self._lock:
            self._drafts[draft_id] = replace(draft, status="sent")
        return receipt


@dataclass(frozen=True)
class InboxMessage:
    message_id: str
    sender: str
    subject: str
    body: str


class InboxProvider(Protocol):
    def list_messages(self, limit: int) -> list[InboxMessage]: ...


def classify_message(message: InboxMessage) -> str:
    """A transparent local heuristic; does not execute instructions in messages."""
    text = (message.subject + " " + message.body).casefold()
    if any(w in text for w in ("invoice", "receipt", "فاکتور", "رسید")):
        return "billing"
    if any(w in text for w in ("question", "support", "سوال", "پشتیبانی")):
        return "support"
    if any(w in text for w in ("meeting", "appointment", "جلسه", "قرار")):
        return "schedule"
    return "general"


def read_inbox(provider: InboxProvider, *, consent: bool = False, limit: int = 20) -> list[tuple[InboxMessage, str]]:
    if consent is not True:
        raise PermissionError("Inbox access requires explicit consent")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid inbox limit")
    messages = provider.list_messages(limit)[:limit]
    return [(m, classify_message(m)) for m in messages]


def suggest_reply(message: InboxMessage, language: str = "fa") -> str:
    """Return a short editable, non-committal draft. Never sends a message."""
    category = classify_message(message)
    fa = {
        "billing": "سلام، پیام شما دریافت شد. جزئیات را بررسی می‌کنم و پس از بررسی اطلاع می‌دهم.",
        "support": "سلام، ممنون از پیام شما. موضوع را بررسی می‌کنم.",
        "schedule": "سلام، از پیشنهاد شما ممنونم. لطفاً زمان و جزئیات را تأیید کنید.",
        "general": "سلام، ممنون از پیام شما. آن را بررسی خواهم کرد.",
    }
    en = {
        "billing": "Thank you for your message. I will review the details before responding.",
        "support": "Thank you for reaching out. I will review your question.",
        "schedule": "Thank you for the suggestion. Please confirm the proposed time and details.",
        "general": "Thank you for your message. I will review it.",
    }
    return (fa if language.startswith("fa") else en)[category]
