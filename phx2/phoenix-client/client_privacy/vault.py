import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


class LocalPrivacyVault:
    """Versioned AES-GCM vault with a portable, self-contained encrypted envelope."""

    LEGACY_ITERATIONS = 200_000
    CURRENT_ITERATIONS = 600_000
    AAD_V2 = b"Phoenix client vault v2"

    def __init__(self, passphrase: str, storage_path: str = "phoenix_vault.enc") -> None:
        if not isinstance(passphrase, str) or not passphrase.strip():
            raise ValueError("A nonempty vault passphrase is required")
        self.storage_path = Path(storage_path)
        self._passphrase = passphrase.encode("utf-8")

    def _derive_key(self, salt: bytes, iterations: int) -> bytes:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=iterations,
        )
        return kdf.derive(self._passphrase)

    def encrypt_dict(self, data: dict[str, Any]) -> str:
        if not isinstance(data, dict):
            raise ValueError("Vault state must be a JSON object")
        salt = os.urandom(16)
        nonce = os.urandom(12)
        key = self._derive_key(salt, self.CURRENT_ITERATIONS)
        plaintext = json.dumps(data, ensure_ascii=False).encode("utf-8")
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, self.AAD_V2)
        payload = {
            "v": 2,
            "salt": base64.b64encode(salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        }
        return base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")

    def decrypt_dict(self, encoded_blob: str) -> dict[str, Any]:
        try:
            raw_payload = json.loads(base64.b64decode(encoded_blob, validate=True))
            if not isinstance(raw_payload, dict):
                raise ValueError("Invalid vault envelope")
            version = raw_payload.get("v", 1)
            if type(version) is not int or version not in (1, 2):
                raise ValueError("Unsupported vault version")
            salt = base64.b64decode(raw_payload["salt"], validate=True)
            nonce = base64.b64decode(raw_payload["nonce"], validate=True)
            ciphertext = base64.b64decode(raw_payload["ciphertext"], validate=True)
            if len(salt) != 16 or len(nonce) != 12 or len(ciphertext) < 16:
                raise ValueError("Invalid vault parameters")
            # Version 1 was unversioned on disk. Its salt is already in the
            # envelope; the legacy per-device .salt file is not needed to decrypt.
            iterations = self.LEGACY_ITERATIONS if version == 1 else self.CURRENT_ITERATIONS
            aad = None if version == 1 else self.AAD_V2
            key = self._derive_key(salt, iterations)
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
            data = json.loads(plaintext)
            if not isinstance(data, dict):
                raise ValueError("Invalid vault state")
            return data
        except (InvalidTag, ValueError, TypeError, KeyError) as exc:
            raise ValueError("Vault backup is invalid, altered, or the passphrase is incorrect") from exc

    def save_local_state(self, state: dict[str, Any]) -> None:
        blob = self.encrypt_dict(state)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            # Create an owner-only file on POSIX and atomically replace the old
            # vault only after the encrypted contents have been written.
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.storage_path.parent,
                prefix=".phoenix-vault-", delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(blob)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.storage_path)
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()

    def load_local_state(self) -> dict[str, Any]:
        try:
            blob = self.storage_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return {}
        # An empty or corrupt existing vault is an error, not empty user state.
        return self.decrypt_dict(blob)

    def export_e2ee_backup(self) -> str:
        return self.encrypt_dict(self.load_local_state())

    def import_e2ee_backup(self, encrypted_blob: str) -> dict[str, Any]:
        # Authenticate and decrypt the source first; a failed restore must never
        # overwrite the destination vault.
        state = self.decrypt_dict(encrypted_blob)
        self.save_local_state(state)
        return state

    @staticmethod
    def backup_fingerprint(encrypted_blob: str) -> str:
        """Fingerprint the encrypted envelope, not guessable plaintext state."""
        return hashlib.sha256(encrypted_blob.encode("ascii")).hexdigest()

    @staticmethod
    def state_fingerprint(state: dict[str, Any]) -> str:
        """Legacy local-only helper; never send this plaintext digest to a server."""
        canonical = json.dumps(state, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()
