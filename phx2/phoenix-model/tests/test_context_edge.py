from dataclasses import replace
import unittest
import torch
from phoenix_model import ModelConfig, PhoenixTransformer, ByteTokenizer
from phoenix_model.mini import encode, prompt
from phoenix_model.mini_chat import answer


class ContextEdge(unittest.TestCase):
    def test_last_logit_predicts_eos(self):
        tok = ByteTokenizer()
        model = PhoenixTransformer(ModelConfig.smoke()).eval()
        row = dict(language="en", turns=["x", "A"])
        row["turns"][0] *= 63 - len(prompt(row))
        x, y = encode(row, tok, 64)
        self.assertEqual((len(x), y[-1].item()), (64, tok.EOS))
        with self.assertRaises(ValueError):
            encode(row, tok, 63)
        for cached in (False, True):
            ids = model.generate(x[None, :-1], max_new_tokens=2, eos_id=None,
                                 use_cache=cached, preallocate=cached)
            self.assertEqual(ids.shape[1], 65)
        self.assertEqual(answer(model, tok, row["turns"][0], "en")["budget"], 2)
        with self.assertRaises(ValueError):
            model.generate(x[None], max_new_tokens=2)

    def test_probe_separation_and_masked_loss(self):
        from diagnosis import GROUPS, audit, rows
        from phoenix_model.mini import batch
        from phoenix_model import ByteBPETokenizer

        groups = {name: list(rows(name)) for name in GROUPS}
        records = sum(groups.values(), [])
        self.assertEqual(len({r["turns"][0] for r in records}), 48*len(groups))
        for seen, frame, value in zip(groups["train"], groups["frame"], groups["value"]):
            self.assertEqual(seen["turns"][1], frame["turns"][1])
            self.assertNotEqual(seen["turns"][1], value["turns"][1])
        tok = ByteBPETokenizer.train("\n".join(prompt(r)+r["turns"][1] for r in groups["train"]))
        model = PhoenixTransformer(replace(ModelConfig.mini(), vocab_size=tok.VOCAB_SIZE)).eval()
        for row in records:
            audit(row, tok, model.config.context)
        x, y = batch([encode(r, tok, 384) for r in records[:3]])
        with torch.no_grad():
            logits, loss = model(x, y)
            active = y != -100
            expected = torch.nn.functional.cross_entropy(logits[active], y[active])
            torch.testing.assert_close(loss, expected)
