"""Offline portable v2 copy. Authenticate before touching the destination."""
import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import tempfile
import warnings

from client_privacy import LocalPrivacyVault

LIMIT = 5 * 1024 * 1024


def transfer(source, dest, password, confirm):
    if not source.is_file() or dest.is_symlink():
        raise ValueError
    with source.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if not raw or len(raw) > LIMIT:
        raise ValueError
    decoded = base64.b64decode(raw, validate=True)
    if base64.b64encode(decoded) != raw or decoded.count(b'{') != 1 or b'[' in decoded:
        raise ValueError
    obj = json.loads(decoded)
    if (not isinstance(obj, dict) or list(obj) != ["v", "salt", "nonce", "ciphertext"]
            or obj["v"] != 2 or decoded not in (json.dumps(obj).encode(),
                                                 json.dumps(obj, separators=(",", ":")).encode())):
        raise ValueError
    for field in ("salt", "nonce", "ciphertext"):
        value = obj[field]
        if base64.b64encode(base64.b64decode(value, validate=True)).decode() != value:
            raise ValueError
    state = LocalPrivacyVault(password).decrypt_dict(raw.decode("ascii"))
    if not isinstance(state.get("history"), list) or not all(
            isinstance(turn, dict) and isinstance(turn.get("content"), str) for turn in state["history"]):
        raise ValueError
    # Optional for early clients, but must be usable by PhoenixLocalMemory if present.
    facts = state.get("facts", [])
    if (not isinstance(state.get("preferences", {}), dict)
            or not isinstance(facts, list)
            or not all(isinstance(item, dict)
                       and isinstance(item.get("category"), str)
                       and isinstance(item.get("content"), str) for item in facts)):
        raise ValueError
    exists = dest.exists()
    if exists and (source.samefile(dest) or not dest.is_file() or confirm is None):
        raise ValueError
    if exists and not confirm():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        tmp = Path(folder) / "vault"
        with tmp.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        tmp.chmod(0o600)
        if exists:
            os.replace(tmp, dest)
        else:
            os.link(tmp, dest)
    return True


def run(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["export", "restore"])
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args(argv)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Vault passphrase: ")
        if args.operation == "export":
            transfer(args.vault, args.backup, password, None)
        elif not transfer(args.backup, args.vault, password,
                          lambda: input("Replace entire local vault? Type RESTORE: ") == "RESTORE"):
            print("Cancelled")
            return 1
        print("Encrypted v2 copy completed")
        return 0
    except (Exception, KeyboardInterrupt):
        print("Cancelled or invalid file, passphrase or destination")
        return 2
