import ctypes as c
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

import torch
from prepare_mini import prepare
from phoenix_model.mini import fit, prompt
from phoenix_model.mini_chat import load_mini
from phoenix_model.pack import pack


@unittest.skipUnless(shutil.which("g++"), "requires g++")
class Bridge(unittest.TestCase):
    def test_worker(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, run = root/"data", root/"run"
            prepare(data)
            fit(data, run, 3)
            bundle = root/"mini.pmb"
            subprocess.run([sys.executable, "-m", "phoenix_model.desktop",
                            "--trusted-run", str(run), "--output", str(bundle)], check=True)
            payload = bundle.read_bytes()
            self.assertEqual(len(payload), 880132)
            weights = payload[1020:]
            model, tok = load_mini(run)
            pack(model, root/"ref", reference=True)
            self.assertEqual(weights, (root/"ref").read_bytes())
            lib = root/"mini.so"
            src = Path(__file__).resolve().parents[1]/"native/bridge.cpp"
            subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++17",
                            str(src), "-o", str(lib)], check=True)
            fn = c.CDLL(str(lib)).phoenix_mini_v1
            pointer = c.POINTER(c.c_int32)
            fn.argtypes = [c.c_char_p, c.c_int32, pointer, c.c_int32, pointer, c.c_int32]
            fn.restype = c.c_int32
            out = (c.c_int32*16)()
            for lang, question in (("fa", "سلام فونیکس"), ("en", "Hello Phoenix")):
                text = prompt(dict(language=lang, turns=[question, ""]))
                ids = [256]+tok.encode(text, boundaries=False)
                inputs = (c.c_int32*len(ids))(*ids)
                start = time.perf_counter()
                n = fn(weights, len(weights), inputs, len(ids), out, 16)
                print("BRIDGE_CPU_MS", lang, len(ids), n, (time.perf_counter()-start)*1000)
                self.assertGreater(n, 0)
                expected = model.generate(torch.tensor([ids]), max_new_tokens=16,
                                          eos_id=257, preallocate=True)
                self.assertEqual(out[:n], expected[0, len(ids):].tolist())
                for raw in (weights[:-1], b"FAIL"+weights[4:]):
                    self.assertEqual(fn(raw, len(raw), inputs, len(ids), out, 16), -1)
                self.assertEqual(fn(weights, len(weights), inputs, 129, out, 16), -1)
                self.assertEqual(fn(weights, len(weights), inputs, len(ids), out, 15), -1)
                inputs[1] = 512
                self.assertEqual(fn(weights, len(weights), inputs, len(ids), out, 16), -1)
