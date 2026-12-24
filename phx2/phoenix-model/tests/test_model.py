"""CPU-only synthetic tests; never use private or scraped training data."""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

import torch
from safetensors.torch import load_model
from phoenix_model import ByteTokenizer, ModelConfig, PhoenixTransformer
from phoenix_model.train import pretrain, save_run


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)

    def test_lossless_multilingual_tokenizer(self):
        tokenizer = ByteTokenizer()
        text = "سلام فونیکس! Hello, code: x = 1\n🪶"
        ids = tokenizer.encode(text)
        self.assertEqual(ids[0], tokenizer.BOS)
        self.assertEqual(ids[-1], tokenizer.EOS)
        self.assertEqual(tokenizer.decode(ids, errors="strict"), text)
        with self.assertRaises(ValueError):
            tokenizer.decode([-1])

    def test_config_and_context_validation(self):
        with self.assertRaises(ValueError):
            ModelConfig(width=65)
        with self.assertRaises(ValueError):
            ModelConfig(heads=8, kv_heads=3)
        model = PhoenixTransformer(ModelConfig.smoke())
        with self.assertRaises(ValueError):
            model(torch.zeros((1, 65), dtype=torch.long))
        with self.assertRaises(ValueError):
            model(torch.zeros((1, 3), dtype=torch.float32))

    def test_causality_and_shape(self):
        torch.manual_seed(5)
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        a = torch.tensor([[256, 1, 2, 3, 4]])
        b = torch.tensor([[256, 1, 2, 99, 100]])
        with torch.no_grad():
            logits_a, loss = model(a)
            logits_b, _ = model(b)
        self.assertEqual(logits_a.shape, (1, 5, 258))
        self.assertIsNone(loss)
        torch.testing.assert_close(logits_a[:, :3], logits_b[:, :3], atol=1e-6, rtol=1e-5)
        self.assertIs(model.embedding.weight, model.head.weight)

    def test_generation_is_bounded(self):
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        prompt = torch.tensor([[256, 65]])
        result = model.generate(prompt, max_new_tokens=4)
        self.assertTrue(2 <= result.shape[1] <= 6)
        torch.testing.assert_close(result[:, :2], prompt)
        with self.assertRaises(ValueError):
            model.generate(prompt, max_new_tokens=64)
        with self.assertRaises(RuntimeError):
            model.train().generate(prompt, max_new_tokens=1)

    def test_cpu_training_and_safe_checkpoint_roundtrip(self):
        tok = ByteTokenizer()
        # Independently constructed synthetic data, for mechanical testing only.
        train = torch.tensor(tok.encode("abc سلام " * 120), dtype=torch.long)
        val = torch.tensor(tok.encode("bc سلام abc " * 100), dtype=torch.long)
        config = ModelConfig.smoke()
        model, metrics = pretrain(config, train, val, steps=24, length=32,
                                  batch_size=4, lr=0.003, seed=123)
        print("scratch smoke parameters:", metrics["parameters"],
              "validation loss:", metrics["initial_validation_loss"],
              "->", metrics["final_validation_loss"])
        self.assertLess(metrics["final_validation_loss"], metrics["initial_validation_loss"])
        self.assertTrue(math.isfinite(metrics["last_training_loss"]))
        prompt = torch.tensor([[256, 97, 98]])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            save_run(output, model, metrics)
            meta = json.loads((output / "run.json").read_text())
            self.assertEqual(meta["status"], "experimental_unapproved")
            weights = output / "model.safetensors"
            self.assertEqual(meta["weights_sha256"], hashlib.sha256(weights.read_bytes()).hexdigest())
            restored = PhoenixTransformer(config).eval()
            load_model(restored, str(weights), strict=True)
            with torch.no_grad():
                torch.testing.assert_close(model(prompt)[0], restored(prompt)[0])
            with self.assertRaises(FileExistsError):
                save_run(output, model, metrics)

    def test_training_rejects_identical_validation_corpus(self):
        tokens = torch.arange(80, dtype=torch.long)
        with self.assertRaises(ValueError):
            pretrain(ModelConfig.smoke(), tokens, tokens.clone(), steps=1, length=32)


if __name__ == "__main__":
    unittest.main()
