from datetime import datetime, timezone
from typing import Any
from client_privacy.vault import LocalPrivacyVault


class PhoenixLocalMemory:
    """مدیریت حافظه بلندمدت، تاریخچه مکالمات و ترجیحات کاربر روی خود دستگاه"""

    def __init__(self, vault: LocalPrivacyVault, max_history_items: int = 200) -> None:
        self.vault = vault
        self.max_history_items = max_history_items
        self._state: dict[str, Any] = self._load_or_init()

    def _load_or_init(self) -> dict[str, Any]:
        raw = self.vault.load_local_state()
        return {
            "preferences": raw.get("preferences", {}),
            "facts": raw.get("facts", []),
            "history": raw.get("history", []),
            "updated_at": raw.get("updated_at", datetime.now(timezone.utc).isoformat()),
        }

    def save(self) -> None:
        self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.vault.save_local_state(self._state)

    def set_preference(self, key: str, value: Any) -> None:
        clean_key = key.strip()
        if not clean_key:
            return
        self._state["preferences"][clean_key] = value
        self.save()

    def get_preference(self, key: str, default: Any = None) -> Any:
        return self._state["preferences"].get(key, default)

    def get_all_preferences(self) -> dict[str, Any]:
        return dict(self._state["preferences"])

    def remember_fact(self, category: str, content: str) -> None:
        clean_content = content.strip()
        if not clean_content:
            return
        for item in self._state["facts"]:
            if item.get("category") == category and item.get("content") == clean_content:
                return
        self._state["facts"].append(
            {
                "category": category.strip() or "general",
                "content": clean_content,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.save()

    def get_facts(self, category: str | None = None) -> list[dict[str, Any]]:
        if not category:
            return list(self._state["facts"])
        return [f for f in self._state["facts"] if f.get("category") == category]

    def append_history(self, role: str, content: str, meta: dict[str, Any] | None = None) -> None:
        if not content.strip():
            return
        self._state["history"].append(
            {
                "role": role,
                "content": content,
                "meta": meta or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        if len(self._state["history"]) > self.max_history_items:
            self._state["history"] = self._state["history"][-self.max_history_items :]
        self.save()

    def get_recent_history(self, limit: int = 10) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        return list(self._state["history"][-limit:])

    def build_context_summary(self, history_limit: int = 6) -> dict[str, Any]:
        return {
            "preferences": self.get_all_preferences(),
            "known_facts": self.get_facts(),
            "recent_messages": self.get_recent_history(limit=history_limit),
        }

    def prepare_sync_payload(self, previous_state_hash: str | None = None) -> dict[str, str | None]:
        encrypted_blob = self.vault.export_e2ee_backup()
        state_hash = self.vault.backup_fingerprint(encrypted_blob)
        return {"encrypted_blob": encrypted_blob, "state_hash": state_hash, "previous_state_hash": previous_state_hash}

    def restore_from_sync_blob(self, encrypted_blob: str) -> None:
        self._state = self.vault.import_e2ee_backup(encrypted_blob)