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

    def test_cached_logits_match_full_prefix(self):
        torch.manual_seed(17)
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        tokens = torch.tensor([[256, 1, 7, 42, 4, 8]])
        with torch.no_grad():
            prefill, cache = model._decode(tokens[:, :3])
            full, _ = model(tokens[:, :3])
            torch.testing.assert_close(prefill, full, atol=1e-6, rtol=1e-5)
            self.assertEqual(len(cache), model.config.layers)
            for k, v in cache:
                self.assertEqual(k.shape, (1, model.config.kv_heads, 3, 16))
                self.assertEqual(k.shape, v.shape)
            for length in range(4, tokens.shape[1] + 1):
                actual, cache = model._decode(tokens[:, length-1:length], cache)
                expected, _ = model(tokens[:, :length])
                torch.testing.assert_close(actual[:, -1], expected[:, -1], atol=2e-6, rtol=1e-5)
                for k, v in cache:
                    self.assertEqual(k.shape[2], length)
                    self.assertEqual(k.shape[1], model.config.kv_heads)
                    self.assertEqual(k.shape, v.shape)

    def test_cached_generation_matches_reference_and_has_no_session_state(self):
        torch.manual_seed(91)
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        prompt = torch.tensor([[256, 1, 7, 42, 4, 8]])
        args = dict(max_new_tokens=8, eos_id=None)
        before = model.generate(prompt, use_cache=True, **args)
        reference = model.generate(prompt, use_cache=False, **args)
        torch.testing.assert_close(before, reference)
        model.generate(torch.tensor([[256, 85]]), **args)
        after = model.generate(prompt, **args)
        torch.testing.assert_close(before, after)
        self.assertEqual(after.shape, (1, 14))
        self.assertFalse(any("cache" in key for key in model.state_dict()))
        with self.assertRaises(ValueError):
            model.generate(prompt, eos_id=-1)
        torch.testing.assert_close(model.generate(prompt, max_new_tokens=0), prompt)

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
