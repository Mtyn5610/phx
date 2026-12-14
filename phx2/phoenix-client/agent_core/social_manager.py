from dataclasses import dataclass, field
from datetime import datetime, timezone
import uuid


@dataclass
class SocialActionDraft:
    draft_id: str
    platform: str
    action_type: str  # "post" | "reply" | "email"
    target: str
    content: str
    approved: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class SocialMediaManager:
    """مدیریت پیش‌نویس پیام‌ها و پست‌ها با الزام تأیید انسانی قبل از انتشار"""

    def __init__(self) -> None:
        self._pending_drafts: dict[str, SocialActionDraft] = {}

    def create_draft(self, platform: str, action_type: str, target: str, content: str) -> SocialActionDraft:
        draft_id = str(uuid.uuid4())[:8]
        draft = SocialActionDraft(
            draft_id=draft_id,
            platform=platform,
            action_type=action_type,
            target=target,
            content=content,
        )
        self._pending_drafts[draft_id] = draft
        return draft

    def approve_draft(self, draft_id: str) -> SocialActionDraft:
        if draft_id not in self._pending_drafts:
            raise KeyError("پیش‌نویس مورد نظر یافت نشد.")
        draft = self._pending_drafts[draft_id]
        draft.approved = True
        return draft

    def list_pending(self) -> list[SocialActionDraft]:
        return [d for d in self._pending_drafts.values() if not d.approved]
