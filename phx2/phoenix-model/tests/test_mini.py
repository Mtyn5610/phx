import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import torch
from safetensors.torch import load_file

from prepare_mini import prepare
from phoenix_model.answers import assess, benchmark
from phoenix_model.mini import fit, encode, read_rows
from phoenix_model import ByteTokenizer, ModelConfig, PhoenixTransformer


class MiniTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(2)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.meta = prepare(self.data)

    def test_partitions_and_mask(self):
        counts = [v["examples"] for v in self.meta["files"].values()]
        self.assertEqual(counts, [432, 72, 28, 28, 28])
        row = read_rows(self.data, "train")[0]
        tok = ByteTokenizer()
        x, y = encode(row, tok, 1024)
        self.assertEqual(len(x), len(y))
        self.assertEqual(y[y != -100].tolist(),
                         tok.encode(row["turns"][-1], boundaries=False) + [tok.EOS])
        with self.assertRaises(ValueError):
            encode(row, tok, 1)

    def test_resume_matches_continuous(self):
        full, chunk, resumed = [self.root / p for p in ("full", "chunk", "resumed")]
        fit(self.data, full, 4)
        fit(self.data, chunk, 3, every=2)
        saved = self.root / "chunk-step-2"
        stats = fit(self.data, resumed, 2, saved)
        self.assertEqual(stats["steps"], 4)
        for name in ("model.safetensors", "adam.safetensors"):
            a, b = load_file(str(full/name)), load_file(str(resumed/name))
            self.assertEqual(a.keys(), b.keys())
            for key in a:
                self.assertTrue(torch.equal(a[key], b[key]), key)
        with self.assertRaises(ValueError):
            fit(self.data, full, 1)
        with (saved/"adam.safetensors").open("ab") as stream:
            stream.write(b"x")
        with self.assertRaisesRegex(ValueError, "Checkpoint mismatch"):
            fit(self.data, self.root/"bad", 1, saved)

    def test_decode_equivalence(self):
        torch.manual_seed(7)
        model = PhoenixTransformer(ModelConfig.mini()).eval()
        for length in (1, 30, 380):
            tokens = torch.randint(0, 258, (1, length))
            ref = model.generate(tokens, max_new_tokens=4, eos_id=None, use_cache=False)
            for static in (True, False):
                out = model.generate(tokens, max_new_tokens=4, eos_id=None, preallocate=static)
                self.assertTrue(torch.equal(ref, out))

    def test_mini_experiment(self):
        run = self.root / "mini"
        metrics = fit(self.data, run, 200)
        results = assess(run, self.data)
        self.assertEqual(sum(r["total"] for r in results.values()), 84)
        print("PHX_MINI_V2", json.dumps([metrics, results, benchmark(run)]))
