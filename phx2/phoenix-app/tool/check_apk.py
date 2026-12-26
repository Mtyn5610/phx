"""Inspect actual NDK ELF exports in the debug APK, without executing it."""
from pathlib import Path
import subprocess
import tempfile
import zipfile

machines = {"armeabi-v7a": 40, "arm64-v8a": 183, "x86_64": 62}
with zipfile.ZipFile("build/app/outputs/flutter-apk/app-debug.apk") as apk, tempfile.TemporaryDirectory() as tmp:
    for name in apk.namelist():
        if name.lower().endswith((".pmb", ".phm", ".safetensors")):
            raise SystemExit("Unexpected model asset")
    for abi, machine in machines.items():
        blob = apk.read(f"lib/{abi}/libphoenix_mini.so")
        if blob[:4] != b"\x7fELF" or int.from_bytes(blob[18:20], "little") != machine:
            raise SystemExit("Unexpected ELF architecture")
        path = Path(tmp) / "mini.so"
        path.write_bytes(blob)
        symbols = subprocess.check_output(["readelf", "--dyn-syms", "--wide", path], text=True)
        if not any("GLOBAL" in line and "UND" not in line and line.endswith(" phoenix_mini_v1")
                   for line in symbols.splitlines()):
            raise SystemExit("Missing FFI export")
        print("Verified", abi, len(blob), "bytes, phoenix_mini_v1")
