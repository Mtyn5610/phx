"""Check the locally built DLL's PE export directory before packaging."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

ABI = "phoenix_dual_v1"


def check_exports(data, abi=ABI):
    def read(fmt, offset):
        return struct.unpack_from("<" + fmt, data, offset)

    pe, = read("I", 60)
    signature, machine, count = read("4sHH", pe)
    size, flags, magic = read("HHH", pe + 20)
    if (signature, machine, magic) != (b"PE\0\0", 0x8664, 0x20b) or not flags & 0x2000:
        raise ValueError("Expected x64 PE32+ DLL")

    def offset(rva):
        for i in range(count):
            base, length, raw = read("III", pe + 24 + size + 40*i + 12)
            if base <= rva < base + length:
                return raw + (rva - base)
        raise ValueError("Invalid export RVA")

    directory, = read("I", pe + 24 + 112)
    functions, names, _, pointers = read("IIII", offset(directory) + 20)
    if (functions, names) != (1, 1):
        raise ValueError("Expected exactly one named export")
    name, = read("I", offset(pointers))
    if not data.startswith(abi.encode() + b"\0", offset(name)):
        raise ValueError("Unexpected ABI")


if __name__ == "__main__":
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if sha != os.environ["EXPECTED_SOURCE"]:
        raise ValueError("Wrong checkout")
    target = {(): "dual", ("--md",): "md"}[tuple(sys.argv[2:])]
    abi = f"phoenix_{target}_v1"
    dll = Path(sys.argv[1]) / f"phoenix_{target}.dll"
    data = dll.read_bytes()
    check_exports(data, abi)
    record = dict(file=dll.name, source_sha=sha, platform="windows-x64", abi=abi,
                  sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    with dll.with_suffix(".json").open("x") as out:
        json.dump(record, out, indent=2)
    print(json.dumps(record))
