import math
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace

import torch
from phoenix_model import ByteBPETokenizer, ByteTokenizer, ModelConfig, PhoenixTransformer
from phoenix_model.evaluate import restore, score
from phoenix_model.train import save_run


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(2)
        torch.manual_seed(19)

    def test_exact_coverage_across_windows(self):
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        with torch.no_grad():
            model.embedding.weight.zero_()
        tok = ByteTokenizer()
        for text in ("a", "پایتون " * 13, "x" * 64, "x" * 65, "def add(a, b):\n    return a + b\n" * 5):
            result = score(model, tok, text)
            self.assertEqual(result["tokens"], len(text.encode()))
            self.assertAlmostEqual(result["bits_per_byte"], math.log2(258), places=5)
        with self.assertRaises(ValueError):
            score(model, tok, "")

    def test_matches_direct_next_token_loss(self):
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        tok = ByteTokenizer()
        text = "سلام Phoenix"
        ids = torch.tensor([[tok.BOS, *tok.encode(text, boundaries=False)]])
        _, expected = model(ids[:, :-1], ids[:, 1:])
        self.assertAlmostEqual(score(model, tok, text)["nats_per_token"], expected.item(), places=5)

    def test_restore_and_detect_changes(self):
        for tok in (ByteTokenizer(), ByteBPETokenizer.train("سلام code " * 20)):
            cfg = replace(ModelConfig.smoke(), vocab_size=tok.VOCAB_SIZE)
            model = PhoenixTransformer(cfg).eval()
            with tempfile.TemporaryDirectory() as temp:
                run = Path(temp) / "run"
                save_run(run, model, {}, tokenizer=tok)
                restored, loaded = restore(run)
                for name, text in [("fa", "امروز هوا روشن است."), ("en", "The sky is clear."),
                                   ("code", "def square(x):\n    return x*x")]:
                    actual = score(restored, loaded, text)
                    self.assertEqual(actual, score(model, tok, text))
                    self.assertEqual(actual["bytes"], len(text.encode()))
                    self.assertTrue(math.isfinite(actual["bits_per_byte"]))
                if isinstance(tok, ByteBPETokenizer):
                    (run / "tokenizer.json").write_bytes(b"{}")
                    with self.assertRaisesRegex(ValueError, "Tokenizer digest"):
                        restore(run)
                else:
                    (run / "model.safetensors").write_bytes(b"broken")
                    with self.assertRaisesRegex(ValueError, "Weights digest"):
                        restore(run)
