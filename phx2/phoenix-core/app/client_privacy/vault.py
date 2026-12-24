from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class LocalPrivacyVault:
    """
    خزانه رمزنگاری‌شده محلی (E2EE) برای حفاظت از داده‌های کاربر روی دستگاه.
    از PBKDF2-HMAC-SHA256 برای اشتقاق کلید و Fernet (AES-128-CBC + HMAC-SHA256) استفاده می‌کند.
    """

    def __init__(
        self,
        vault_path: str | Path = "phoenix_vault.enc",
        passphrase: str | None = None,
        iterations: int = 200_000,
    ) -> None:
        if not passphrase or not passphrase.strip():
            raise ValueError("Explicit local vault passphrase required")
        if type(iterations) is not int or iterations < 200_000:
            raise ValueError("Invalid KDF iteration count")
        self.vault_path = Path(vault_path)
        self.passphrase = passphrase
        self.iterations = iterations
        self._salt: bytes | None = None
        self._fernet: Fernet | None = None

    def _derive_fernet(self, salt: bytes) -> Fernet:
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            self.passphrase.encode("utf-8"),
            salt,
            self.iterations,
            dklen=32,
        )
        key = base64.urlsafe_b64encode(dk)
        return Fernet(key)

    def _ensure_fernet(self, salt: bytes | None = None) -> Fernet:
        if salt is not None:
            self._salt = salt
            self._fernet = self._derive_fernet(salt)
            return self._fernet
        if self._fernet is None:
            self._salt = os.urandom(16)
            self._fernet = self._derive_fernet(self._salt)
        return self._fernet

    def encrypt_payload(self, payload: dict[str, Any]) -> bytes:
        raw_json = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        salt = os.urandom(16)
        fernet = self._derive_fernet(salt)
        self._salt = salt
        self._fernet = fernet
        token = fernet.encrypt(raw_json)
        envelope = {
            "v": 1,
            "salt": base64.b64encode(salt).decode("ascii"),
            "ciphertext": token.decode("ascii"),
        }
        return json.dumps(envelope, ensure_ascii=False).encode("utf-8")

    def decrypt_payload(self, blob: bytes) -> dict[str, Any]:
        envelope = json.loads(blob.decode("utf-8"))
        if not isinstance(envelope, dict) or type(envelope.get("v")) is not int or envelope["v"] != 1:
            raise ValueError("Unsupported Fernet vault")
        salt = base64.b64decode(envelope["salt"], validate=True)
        if len(salt) != 16:
            raise ValueError("Invalid vault salt")
        token = envelope["ciphertext"].encode("ascii")
        fernet = self._ensure_fernet(salt=salt)
        try:
            raw_json = fernet.decrypt(token)
        except InvalidToken as exc:
            raise ValueError("رمز عبور یا کلید رمزنگاری خزانه نامعتبر است یا داده‌ها تغییر کرده‌اند.") from exc
        data = json.loads(raw_json.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("ساختار داده رمزگشایی‌شده معتبر نیست.")
        return data

    def save_to_disk(self, payload: dict[str, Any]) -> None:
        encrypted_blob = self.encrypt_payload(payload)
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        path = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.vault_path.parent, delete=False) as tmp:
                path = Path(tmp.name)
                tmp.write(encrypted_blob)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(path, self.vault_path)
        finally:
            if path is not None and path.exists():
                path.unlink()

    def load_from_disk(self) -> dict[str, Any] | None:
        if not self.vault_path.exists():
            return None
        encrypted_blob = self.vault_path.read_bytes()
        if not encrypted_blob:
            raise ValueError("Existing vault is empty or damaged")
        return self.decrypt_payload(encrypted_blob)

    def state_hash(self, payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()