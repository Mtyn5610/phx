"""Smoke the standalone Windows development DLL without any model files."""
import ctypes as c
import hashlib
import json
from pathlib import Path
import os
import subprocess

from build_identity import ROOT, check


def smoke(path):
    library = c.CDLL(str(path.resolve()))
    if hasattr(library, "phoenix_compare_v1_cell"):
        raise ValueError("Unexpected audit export")
    compare = library.phoenix_compare_v1
    p, i = c.c_char_p, c.c_int32
    compare.argtypes = [p, i, i, p, i, p, i]
    compare.restype = i
    for data, size in [(None, 15276), (bytes(15276), 15276), (b"x", 1)]:
        if compare(data, size, 37, b"1", 1, b"9", 1) != -1:
            raise ValueError("Invalid blob accepted")


if __name__ == "__main__":
    sha = check(os.environ["EXPECTED_SOURCE"],
                subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    dll = Path(os.environ["RUNNER_TEMP"]) / "compare-dev" / "phoenix_compare.dll"
    smoke(dll)
    with dll.with_suffix(".json").open("x") as output:
        json.dump(dict(source_sha=sha, file=dll.name, sha256=hashlib.sha256(dll.read_bytes()).hexdigest(),
                       platform="windows-x64", abi="phoenix_compare_v1"), output, indent=2)
