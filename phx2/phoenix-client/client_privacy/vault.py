import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


class LocalPrivacyVault:
    """رمزنگاری AES-GCM محلی روی دستگاه کاربر"""

    def __init__(self, passphrase: str, storage_path: str = "phoenix_vault.enc") -> None:
        self.storage_path = Path(storage_path)
        self.salt_path = Path(f"{storage_path}.salt")
        self._salt = self._load_or_create_salt()
        self._key = self._derive_key(passphrase, self._salt)

    def _load_or_create_salt(self) -> bytes:
        if self.salt_path.exists():
            return self.salt_path.read_bytes()
        salt = os.urandom(16)
        self.salt_path.write_bytes(salt)
        return salt

    @staticmethod
    def _derive_key(passphrase: str, salt: bytes) -> bytes:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=200_000,
        )
        return kdf.derive(passphrase.encode("utf-8"))

    def encrypt_dict(self, data: dict[str, Any]) -> str:
        aesgcm = AESGCM(self._key)
        nonce = os.urandom(12)
        plaintext = json.dumps(data, ensure_ascii=False).encode("utf-8")
        ciphertext = aesgcm.encrypt(nonce, plaintext, None)
        payload = {
            "salt": base64.b64encode(self._salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        }
        return base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")

    def decrypt_dict(self, encoded_blob: str) -> dict[str, Any]:
        raw_payload = json.loads(base64.b64decode(encoded_blob.encode("ascii")).decode("utf-8"))
        nonce = base64.b64decode(raw_payload["nonce"])
        ciphertext = base64.b64decode(raw_payload["ciphertext"])
        aesgcm = AESGCM(self._key)
        plaintext = aesgcm.decrypt(nonce, ciphertext, None)
        return json.loads(plaintext.decode("utf-8"))

    def save_local_state(self, state: dict[str, Any]) -> None:
        blob = self.encrypt_dict(state)
        self.storage_path.write_text(blob, encoding="utf-8")

    def load_local_state(self) -> dict[str, Any]:
        if not self.storage_path.exists():
            return {}
        blob = self.storage_path.read_text(encoding="utf-8").strip()
        if not blob:
            return {}
        return self.decrypt_dict(blob)

    def export_e2ee_backup(self) -> str:
        return self.encrypt_dict(self.load_local_state())

    def import_e2ee_backup(self, encrypted_blob: str) -> dict[str, Any]:
        state = self.decrypt_dict(encrypted_blob)
        self.save_local_state(state)
        return state

    @staticmethod
    def state_fingerprint(state: dict[str, Any]) -> str:
        canonical = json.dumps(state, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()