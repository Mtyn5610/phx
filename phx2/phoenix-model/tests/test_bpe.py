"""Synthetic BPE tests; no private data or pretrained vocabularies."""
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

import torch
from phoenix_model import ByteBPETokenizer, ByteTokenizer, ModelConfig
from phoenix_model.train import pretrain, save_run


class BPETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)

    def test_lossless_multilingual_compression_and_manifest(self):
        train_text = "سلام فونیکس برنامه‌نویسی Hello def main():\n    return 42\n" * 60
        tokenizer = ByteBPETokenizer.train(train_text, target_vocab_size=350)
        sample = "سلام فونیکس\n    return 42\tبرنامه‌نویسی! 🪶 فارسی ناشناخته"
        old = ByteTokenizer().encode(sample)
        new = tokenizer.encode(sample)
        print("synthetic BPE tokens:", len(old), "->", len(new),
              "vocabulary:", tokenizer.VOCAB_SIZE)
        self.assertLess(len(new), len(old))
        self.assertEqual(tokenizer.decode(new, errors="strict"), sample)
        self.assertEqual(tokenizer.decode(tokenizer.encode("س" * 800), errors="strict"), "س" * 800)
        exported = json.loads(json.dumps(tokenizer.to_dict()))
        restored = ByteBPETokenizer.from_dict(exported)
        self.assertEqual(restored.encode(sample), new)
        self.assertEqual(ByteBPETokenizer.train(train_text, target_vocab_size=350).to_dict(), exported)
        self.assertEqual(new[0], ByteTokenizer.BOS)
        self.assertEqual(new[-1], ByteTokenizer.EOS)

    def test_invalid_merge_and_vocab_rejected(self):
        for merges in [[[256, 1]], [[258, 2]], [[1, 2], [1, 2]], [[False, 1]]]:
            with self.subTest(merges=merges):
                with self.assertRaises(ValueError):
                    ByteBPETokenizer(merges)
        with self.assertRaises(ValueError):
            ByteBPETokenizer.train("test", target_vocab_size=771)
        with self.assertRaises(ValueError):
            ByteBPETokenizer.from_dict({"format": ByteBPETokenizer.FORMAT, "merges": [], "vocab_size": 259})

    def test_pretrain_uses_bpe_vocab_and_saves_tokenizer_digest(self):
        train_text = "سلام phoenix کد code\n" * 100
        val_text = "phoenix کد hello\n" * 100
        tok = ByteBPETokenizer.train(train_text, target_vocab_size=320)
        config = replace(ModelConfig.smoke(), vocab_size=tok.VOCAB_SIZE)
        model, metrics = pretrain(config, torch.tensor(tok.encode(train_text)),
                                  torch.tensor(tok.encode(val_text)), steps=3,
                                  batch_size=2, length=16, seed=7)
        self.assertTrue(math.isfinite(metrics["final_validation_loss"]))
        prompt = torch.tensor([tok.encode("سلام", boundaries=False)])
        logits, _ = model(prompt)
        self.assertEqual(logits.shape[-1], tok.VOCAB_SIZE)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "run"
            save_run(path, model, metrics, tokenizer=tok)
            data = (path / "tokenizer.json").read_bytes()
            info = json.loads((path / "run.json").read_text())
            self.assertEqual(info["tokenizer_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(info["tokenizer"], ByteBPETokenizer.FORMAT)
            self.assertEqual(ByteBPETokenizer.from_dict(json.loads(data)).encode(val_text), tok.encode(val_text))
            with self.assertRaises(ValueError):
                save_run(Path(temp) / "bad", model, metrics)


if __name__ == "__main__":
    unittest.main()
