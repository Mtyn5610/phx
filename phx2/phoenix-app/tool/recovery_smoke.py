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

password = "synthetic فقط"
state = {"history": [{"role": "user", "content": "نمونه"}], "facts": [], "preferences": {}}


def cli(action, vault, backup, key=password, expected=0, confirm=None):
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
            os.write(fd, (reply + "\n").encode())
        while select.select([fd], [], [], 10)[0]:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            transcript += chunk
        assert os.waitpid(pid, 0)[1] == expected << 8
        assert key.encode() not in transcript and "نمونه".encode() not in transcript
    finally:
        os.close(fd)


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    vault, backup, fresh = [root / name for name in ("original", "export.enc", "restored")]
    LocalPrivacyVault(password, vault).save_local_state(state)
    cli("export", vault, backup)
    cli("export", vault, backup, expected=2)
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
    for invalid in (backup.read_bytes()[:-4], b"A" * (5242880 + 1)):
        backup.write_bytes(invalid)
        cli("restore", fresh, backup, expected=2)
        assert fresh.read_bytes() == before
    print("Offline recovery smoke passed")
