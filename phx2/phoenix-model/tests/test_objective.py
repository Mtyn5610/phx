import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import torch
from safetensors.torch import load_file

from prepare_mini import prepare
from phoenix_model.evaluate import digest
from phoenix_model.mini import example_loss, fit


class ObjectiveTests(unittest.TestCase):
    def test_masked_mean(self):
        logits = torch.tensor([[[1., 2.], [3., 0.]], [[2., 0.], [3., 1.]]], requires_grad=True)
        targets = torch.tensor([[-100, 0], [0, 1]])
        loss = example_loss(logits, targets)
        ce = torch.nn.functional.cross_entropy
        expected = (ce(logits[0, 1:], targets[0, 1:]) + ce(logits[1], targets[1])) / 2
        torch.testing.assert_close(loss, expected)
        loss.backward()
        self.assertEqual(logits.grad[0, 0].abs().sum().item(), 0)
        with self.assertRaises(ValueError):
            example_loss(logits, torch.full_like(targets, -100))

    def test_cli_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, part, resumed, full = [root/k for k in ("data", "part", "resumed", "full")]
            prepare(data)
            cli = [sys.executable, "-m", "phoenix_model.mini", "--data", str(data),
                   "--output", str(part), "--confirm-authorized-data", "--steps", "1",
                   "--seed", "173", "--objective", "example"]
            subprocess.run(cli, check=True, timeout=60, capture_output=True)
            for seed, objective in ((42, "example"), (173, "token")):
                with self.assertRaisesRegex(ValueError, "Different dataset"):
                    fit(data, resumed, 1, part, seed=seed, objective=objective)
            fit(data, resumed, 1, part, seed=173, objective="example")
            fit(data, full, 2, seed=173, objective="example")
            a, b = [load_file(str(p/"model.safetensors")) for p in (resumed, full)]
            self.assertTrue(all(torch.equal(a[k], b[k]) for k in a))
            subprocess.run([sys.executable, "-m", "phoenix_model.mini_chat", "--run", str(full),
                            "--language", "fa", "--confirm-experimental"], input="سلام".encode(),
                           capture_output=True, check=True, timeout=30)

    def test_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, part = root/"data", root/"part"
            prepare(data)
            fit(data, part, 1)
            run, checks = part/"run.json", part/"resume.json"
            meta = json.loads(run.read_text())
            spec = meta["metrics"]["spec"]
            self.assertEqual((spec.pop("seed"), spec.pop("objective")), (42, "token"))
            run.write_text(json.dumps(meta))
            checks.write_text(json.dumps({**json.loads(checks.read_text()), "run": digest(run)}))
            self.assertEqual(fit(data, root/"next", 1, part)["steps"], 2)
