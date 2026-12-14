from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.client_privacy.vault import LocalPrivacyVault


class PhoenixLocalMemory:
    """
    حافظه محلی کاربر روی دستگاه با تکیه بر LocalPrivacyVault.
    ترجیحات، پروفایل‌ها و تاریخچه گفت‌وگو را بدون ارسال به سرور مدیریت می‌کند.
    """

    def __init__(
        self,
        storage_path: str | Path = "phoenix_local_memory.enc",
        passphrase: str = "phoenix-local-dev-key",
        vault: LocalPrivacyVault | None = None,
    ) -> None:
        self.storage_path = Path(storage_path)
        self.vault = vault or LocalPrivacyVault(
            vault_path=self.storage_path,
            passphrase=passphrase,
        )
        self._data: dict[str, Any] = {
            "preferences": {},
            "history": [],
        }
        self.load()

    def get_all_preferences(self) -> dict[str, Any]:
        prefs = self._data.get("preferences", {})
        return dict(prefs) if isinstance(prefs, dict) else {}

    def get_preference(self, key: str, default: Any = None) -> Any:
        return self.get_all_preferences().get(key, default)

    def set_preference(self, key: str, value: Any) -> None:
        if not isinstance(self._data.get("preferences"), dict):
            self._data["preferences"] = {}
        self._data["preferences"][key] = value

    def append_history(
        self,
        role: str,
        content: str,
        meta: dict[str, Any] | None = None,
    ) -> None:
        if not isinstance(self._data.get("history"), list):
            self._data["history"] = []
        self._data["history"].append(
            {
                "role": role,
                "content": content,
                "meta": meta or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def build_context_summary(self, history_limit: int = 6) -> dict[str, Any]:
        history = self._data.get("history", [])
        recent = history[-history_limit:] if history_limit > 0 else []
        return {
            "preferences": self.get_all_preferences(),
            "recent_history": recent,
        }

    def save(self) -> None:
        self.vault.save_to_disk(self._data)

    def load(self) -> None:
        loaded = self.vault.load_from_disk()
        if loaded is None:
            self._data = {"preferences": {}, "history": []}
            return
        self._data = {
            "preferences": dict(loaded.get("preferences", {})),
            "history": list(loaded.get("history", [])),
        }

    def get_state_hash(self) -> str:
        return self.vault.state_hash(self._data)