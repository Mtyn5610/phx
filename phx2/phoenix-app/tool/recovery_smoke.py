"""Linux terminal smoke using only temporary synthetic state."""
import os
from pathlib import Path
import pty
import select
import sys
from tempfile import TemporaryDirectory
import subprocess

client = Path(__file__).resolve().parents[2] / "phoenix-client"
sys.path.insert(0, str(client))
from client_privacy import LocalPrivacyVault
from client_privacy.vault import VaultConflict, vault_commit
from recovery import transfer
from unittest.mock import patch

password = "synthetic فقط"
state = {"history": [{"role": "user", "content": "نمونه"}], "facts": [], "preferences": {}}


def cli(action, vault, backup, key=password, expected=0, confirm=None, before_confirm=None):
    pid, fd = pty.fork()
    if pid == 0:
        os.execv(sys.executable, [sys.executable, str(client / "main_client.py"),
                                "backup", action, "--vault", str(vault), str(backup)])
    transcript = b""
    try:
        for prompt, reply in [(b"passphrase: ", key), (b"RESTORE: ", confirm)]:
            if reply is None:
                break
            while prompt not in transcript:
                assert select.select([fd], [], [], 10)[0]
                transcript += os.read(fd, 4096)
            if prompt == b"RESTORE: " and before_confirm:
                before_confirm()
            os.write(fd, (reply + "\n").encode())
        while select.select([fd], [], [], 10)[0]:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            transcript += chunk
        if confirm is None and b"RESTORE: " in transcript:
            os.write(fd, b"no\n")
        assert os.waitpid(pid, 0)[1] == expected << 8
        assert confirm is not None or b"RESTORE: " not in transcript
        assert key.encode() not in transcript and "نمونه".encode() not in transcript
    finally:
        os.close(fd)


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    vault, backup, fresh = [root / name for name in ("original", "export.enc", "restored")]
    LocalPrivacyVault(password, vault).save_local_state(state)
    cli("export", vault, backup)
    cli("export", vault, backup, expected=2)
    for name, changes in [("preferences", {"preferences": []}), ("facts", {"facts": [3]})]:
        malformed = root / name
        LocalPrivacyVault(password, malformed).save_local_state({**state, **changes})
        original = vault.read_bytes()
        cli("restore", vault, malformed, expected=2)
        assert vault.read_bytes() == original
    print("Rejected authenticated invalid metadata before confirmation")
    if "--python-only" not in sys.argv:
        subprocess.run(["dart", "tool/recovery_smoke.dart", tmp], check=True, timeout=240)
        backup = root / "fresh.enc"
    cli("restore", fresh, backup)
    assert LocalPrivacyVault(password, fresh).load_local_state() == state
    before = fresh.read_bytes()
    cli("restore", fresh, backup, "incorrect", 2)
    cli("restore", fresh, backup, expected=1, confirm="no")
    assert fresh.read_bytes() == before
    cli("restore", fresh, backup, confirm="RESTORE")
    # Another session saves after the confirmation prompt has been displayed.
    newer = {**state, "preferences": {"language": "fa"}}
    def concurrent_save():
        LocalPrivacyVault(password, fresh).save_local_state(newer)

    cli("restore", fresh, backup, expected=2, confirm="RESTORE", before_confirm=concurrent_save)
    assert LocalPrivacyVault(password, fresh).load_local_state() == newer
    print("Preserved concurrent save during confirmation")
    stale = LocalPrivacyVault(password, fresh)
    assert stale.load_local_state() == newer
    with vault_commit(fresh):
        cli("restore", fresh, backup, expected=2, confirm="RESTORE")
    assert stale.load_local_state() == newer

    # A second process attempts a real save *after* the last version check.
    replace = os.replace
    def interleave(src, dest):
        subprocess.run([sys.executable, "-B", "-c", """
import sys
from client_privacy.vault import LocalPrivacyVault, VaultConflict
vault = LocalPrivacyVault('synthetic فقط', sys.argv[1])
vault.load_local_state()
try:
    vault.save_local_state({'history': []})
except VaultConflict:
    sys.exit(0)
sys.exit(1)
""", str(dest)], cwd=client, timeout=15, check=True)
        replace(src, dest)

    with patch.object(os, "replace", interleave):
        assert transfer(backup, fresh, password, lambda: True)
    assert fresh.read_bytes() == backup.read_bytes()
    stale.export_e2ee_backup()
    try:
        stale.save_local_state(newer)
        raise AssertionError("stale save succeeded")
    except VaultConflict:
        pass
    assert fresh.read_bytes() == backup.read_bytes()
    print("Contended CLI restore, check-to-rename save and stale save rejected")
    before = fresh.read_bytes()
    for invalid in (backup.read_bytes()[:-4], b"A" * (5242880 + 1)):
        backup.write_bytes(invalid)
        cli("restore", fresh, backup, expected=2)
        assert fresh.read_bytes() == before
    print("Offline recovery smoke passed")
