import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


# Load the separate client package without confusing it with app.client_privacy.
CLIENT_VAULT_PATH = Path(__file__).resolve().parents[2] / "phoenix-client" / "client_privacy" / "vault.py"
spec = importlib.util.spec_from_file_location("phoenix_client_vault", CLIENT_VAULT_PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
LocalPrivacyVault = module.LocalPrivacyVault

PASSPHRASE = "synthetic vault test passphrase"
STATE = {"preferences": {"language": "fa"}, "history": [{"content": "synthetic"}]}


def test_cross_device_restore_does_not_depend_on_destination_salt(tmp_path):
    a = LocalPrivacyVault(PASSPHRASE, tmp_path / "device-a" / "vault.enc")
    b = LocalPrivacyVault(PASSPHRASE, tmp_path / "device-b" / "vault.enc")
    a.save_local_state(STATE)
    b.save_local_state({"previous": True})
    assert b.import_e2ee_backup(a.export_e2ee_backup()) == STATE
    assert b.load_local_state() == STATE
    assert not list(tmp_path.rglob("*.salt"))
    assert b.export_e2ee_backup() != a.export_e2ee_backup()


def test_restore_wrong_key_or_tampered_backup_never_overwrites(tmp_path):
    source = LocalPrivacyVault(PASSPHRASE, tmp_path / "source.enc")
    dest = LocalPrivacyVault("different synthetic passphrase", tmp_path / "dest.enc")
    source.save_local_state(STATE)
    dest.save_local_state({"keep": True})
    previous = dest.storage_path.read_bytes()
    blob = source.export_e2ee_backup()
    with pytest.raises(ValueError):
        dest.import_e2ee_backup(blob)
    assert dest.storage_path.read_bytes() == previous

    # Change the authenticated ciphertext while leaving the envelope valid.
    payload = json.loads(base64.b64decode(blob))
    ciphertext = bytearray(base64.b64decode(payload["ciphertext"]))
    ciphertext[-1] ^= 1
    payload["ciphertext"] = base64.b64encode(ciphertext).decode("ascii")
    modified = base64.b64encode(json.dumps(payload).encode()).decode("ascii")
    previous = source.storage_path.read_bytes()
    with pytest.raises(ValueError):
        source.import_e2ee_backup(modified)
    assert source.storage_path.read_bytes() == previous


def test_unversioned_aes_gcm_backup_remains_readable(tmp_path):
    # Recreate an old envelope using synthetic data, not a real user's vault.
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", PASSPHRASE.encode(), salt, 200_000, dklen=32)
    ciphertext = AESGCM(key).encrypt(nonce, json.dumps(STATE).encode(), None)
    envelope = {
        "salt": base64.b64encode(salt).decode(),
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ciphertext).decode(),
    }
    legacy = base64.b64encode(json.dumps(envelope).encode()).decode()
    vault = LocalPrivacyVault(PASSPHRASE, tmp_path / "legacy.enc")
    vault.storage_path.write_text(legacy)
    assert vault.load_local_state() == STATE
    vault.save_local_state(STATE)
    assert json.loads(base64.b64decode(vault.storage_path.read_text()))["v"] == 2


def test_empty_existing_vault_fails_closed(tmp_path):
    vault = LocalPrivacyVault(PASSPHRASE, tmp_path / "empty.enc")
    assert vault.load_local_state() == {}
    vault.storage_path.touch()
    with pytest.raises(ValueError):
        vault.load_local_state()


def test_failed_atomic_replace_keeps_old_vault(tmp_path, monkeypatch):
    vault = LocalPrivacyVault(PASSPHRASE, tmp_path / "vault.enc")
    vault.save_local_state(STATE)
    before = vault.storage_path.read_bytes()

    def fail_replace(*args):
        raise OSError("synthetic filesystem error")

    monkeypatch.setattr(module.os, "replace", fail_replace)
    with pytest.raises(OSError):
        vault.save_local_state({"different": True})
    assert vault.storage_path.read_bytes() == before
    assert not list(tmp_path.glob(".phoenix-vault-*"))


def test_backup_fingerprint_is_ciphertext_digest(tmp_path):
    vault = LocalPrivacyVault(PASSPHRASE, tmp_path / "vault.enc")
    blob = vault.encrypt_dict(STATE)
    assert vault.backup_fingerprint(blob) == hashlib.sha256(blob.encode("ascii")).hexdigest()
    assert vault.backup_fingerprint(blob) != vault.state_fingerprint(STATE)


def test_sync_payload_hashes_actual_encrypted_blob(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(CLIENT_VAULT_PATH.parents[1]))
    from client_privacy import PhoenixLocalMemory

    vault = LocalPrivacyVault(PASSPHRASE, tmp_path / "sync.enc")
    memory = PhoenixLocalMemory(vault)
    memory.set_preference("language", "fa")
    payload = memory.prepare_sync_payload()
    assert payload["state_hash"] == hashlib.sha256(payload["encrypted_blob"].encode("ascii")).hexdigest()
    assert vault.decrypt_dict(payload["encrypted_blob"])["preferences"] == {"language": "fa"}
