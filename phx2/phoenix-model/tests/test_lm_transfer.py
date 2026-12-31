import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from safetensors.torch import load_file
import torch

from lm_study import warm
import notebooks
import prepare_mini
from phoenix_model.mini import ByteBPETokenizer, fit, prompt, read_rows
from phoenix_model.mini_chat import load_mini


class Transfer(unittest.TestCase):
    def test_authored_groups(self):
        docs = list(notebooks.documents())
        self.assertEqual(len({notebooks.key(d) for _,_,d in docs}), 816)
        for lang in ("fa","en"):
            for j in range(12):
                self.assertEqual(sum(l == lang and i == j for l,i,_ in docs), 34)

    def test_stage_boundary_and_resume(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, lm = root/"data", root/"lm"
            prepare_mini.prepare(data)
            text = "\n".join(prompt(r)+r["turns"][-1] for r in read_rows(data,"train"))
            tok = ByteBPETokenizer.train(text)
            warm(tok.encode(text[:500]), tok, 42, lm)
            full, part, resumed = (root/name for name in ("full","part","resumed"))
            fit(data, full, 3, lm_run=lm)
            fit(data, part, 1, lm_run=lm)
            fit(data, resumed, 2, resume=part, lm_run=lm)
            load_mini(resumed)
            for name in ("model.safetensors", "adam.safetensors"):
                a,b = (load_file(str(p/name)) for p in (full,resumed))
                self.assertEqual(a.keys(), b.keys())
                for k in a:
                    self.assertTrue(torch.equal(a[k], b[k]))
            with self.assertRaises(ValueError):
                fit(data, root/"wrong", 1, resume=part, lm_run=full)
            with self.assertRaises(ValueError):
                fit(data, root/"digits", 1, lm_run=lm, digit_policy="digits-v1")
