"""Verify CI checkout and inventory the final payload, before upload-artifact."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "phoenix-build.json"
PRIMARY = {"windows": "phoenix_app.exe", "android": "app-debug.apk"}


def check(expected, actual):
    if (not re.fullmatch("[0-9a-f]{40}", expected) or expected == "0" * 40
            or actual != expected):
        raise ValueError("Missing or mismatched source commit")
    return actual


def stamp(root, sha):
    client = root.parent / "phoenix-client/main_client.py"
    for path, marker, replacement in [(root / "lib/build_identity.dart", "const sourceRevision = '';", f"const sourceRevision = '{sha}';"),
                         (client, '    revision = ""', f'    revision = "{sha}"')]:
        text = path.read_text(encoding="utf8")
        if text.count(marker) != 1:
            raise ValueError("Expected unstamped checkout")
        path.write_text(text.replace(marker, replacement), encoding="utf8")
    output = subprocess.check_output([sys.executable, "-B", "-S", str(client), "--version"])
    if output.decode().strip() != "Phoenix CLI " + sha:
        raise ValueError("CLI version mismatch")


def manifest(folder, target, sha):
    files = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if any(part.startswith(".") for part in path.relative_to(folder).parts):
            continue  # upload-artifact excludes hidden files
        if path.is_symlink() or path.suffix.lower() in {".pmb", ".phm", ".safetensors"}:
            raise ValueError("Unexpected payload")
        if path.is_file() and name != MANIFEST:
            with path.open("rb") as stream:
                files[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if PRIMARY[target] not in files or not (folder / PRIMARY[target]).stat().st_size:
        raise ValueError("Missing native binary")
    return (json.dumps(dict(component="phoenix-app", platform=target, source_sha=sha,
                            build_id=f"{target}-{sha}", sha256=files),
                       sort_keys=True, indent=2) + "\n").encode()


def validate_id(value):
    # download-artifact parses IDs as JavaScript numbers.
    if not re.fullmatch(r"[1-9][0-9]{0,15}", value) or int(value) >= 2**53:
        raise ValueError("Expected one safe upload ID")


def verify(root, source, target, sha, first, retry):
    attempt = {("success", "skipped"): "first", ("failure", "success"): "retry"}.get((first, retry))
    if not attempt:
        raise ValueError("No unique successful download")
    extracted = root / attempt
    expected = (source / MANIFEST).read_bytes()
    if (extracted / MANIFEST).read_bytes() != expected or manifest(extracted, target, sha) != expected:
        raise ValueError("Downloaded artifact mismatch")


def main(action):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Native CI only")
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    sha = check(os.environ.get("EXPECTED_SOURCE", ""), actual)
    if action == "stamp":
        stamp(ROOT, sha)
        print("Verified source", sha)
        return
    root = ROOT / "build/upload-check"
    if action == "prepare":
        validate_id(os.environ.get("UPLOAD_ID", ""))
        root.mkdir()
        return
    target = action.removeprefix("verify-")
    folder = ROOT / ("build/alpha-android" if target == "android"
                     else "build/windows/x64/runner/Release")
    if action.startswith("verify-"):
        verify(root, folder, target, sha, os.environ["FIRST"], os.environ["RETRY"])
        print("Verified downloaded payload", target, sha)
        return
    if action == "android":
        folder.mkdir()
        shutil.copyfile(ROOT / "build/app/outputs/flutter-apk/app-debug.apk", folder / PRIMARY[action])
    output = folder / MANIFEST
    with output.open("xb") as stream:
        stream.write(manifest(folder, action, sha))
    if output.read_bytes() != manifest(folder, action, sha):
        raise ValueError("Changed payload")
    print("Verified payload", action, sha, json.loads(output.read_bytes())["sha256"][PRIMARY[action]])


if __name__ == "__main__":
    main(sys.argv[1])
