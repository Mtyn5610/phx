import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

from prepare_seed import build, examples, prepare


class SeedTests(unittest.TestCase):
    def test_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"a", Path(tmp)/"b"
            manifest = prepare(a)
            self.assertEqual(manifest, prepare(b))
            self.assertEqual([v["examples"] for v in manifest["files"].values()],
                             [72, 36, 12, 12, 12])
            for name, info in manifest["files"].items():
                data = (a / (name + ".txt")).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), info["sha256"])
            with self.assertRaises(FileExistsError):
                prepare(a)

    def test_leaks(self):
        rows = list(examples())
        with self.assertRaisesRegex(ValueError, "family"):
            build(rows + [("val", "fa", "sum", ("مثال", "پاسخ"))])
        with self.assertRaisesRegex(ValueError, "Repeated"):
            build(rows + [("val", "fa", "another", (rows[0][3][0], "پاسخ"))])

    def test_cpu_roundtrip(self):
        from dataclasses import replace
        import torch
        from phoenix_model import ByteBPETokenizer, ModelConfig
        from phoenix_model.train import read_corpus, read_text, pretrain, save_run
        from phoenix_model.evaluate import restore, score

        torch.set_num_threads(2)
        with tempfile.TemporaryDirectory() as tmp:
            data, run = Path(tmp)/"data", Path(tmp)/"run"
            prepare(data)
            tok = ByteBPETokenizer.train(read_text(data/"train.txt"), target_vocab_size=384)
            cfg = replace(ModelConfig.smoke(), vocab_size=tok.VOCAB_SIZE)
            model, metrics = pretrain(cfg, read_corpus(data/"train.txt", tok),
                                      read_corpus(data/"val.txt", tok), steps=100, length=64)
            save_run(run, model, metrics, tokenizer=tok)
            restored, tokenizer = restore(run)
            results = {}
            for lang in ("fa", "en", "code"):
                report = score(restored, tokenizer, read_text(data/f"heldout-{lang}.txt"))
                self.assertTrue(math.isfinite(report["bits_per_byte"]))
                results[lang] = report["bits_per_byte"]
            print("PHX_SEED_V1", json.dumps({"metrics": metrics, "bits_per_byte": results}))
