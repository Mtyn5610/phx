import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import torch
from safetensors.torch import load_file

from prepare_mini import prepare
from phoenix_model.answers import assess, benchmark, familiar
from phoenix_model.evaluate import restore
from phoenix_model.pack import pack
from phoenix_model.mini import fit, encode, read_rows
from phoenix_model.mini_chat import answer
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

    def test_early_stopping_retains_best_checkpoint(self):
        target = self.root / "early"
        with patch("phoenix_model.mini.validation", side_effect=[6.0, 4.0, 5.0, 6.0]):
            metrics = fit(self.data, target, 8, every=1, patience=2)
        self.assertEqual(metrics["steps"], 3)
        self.assertTrue(metrics["stopped_early"])
        self.assertEqual(metrics["best_validation_step"], 1)
        self.assertEqual(metrics["best_validation_loss"], 4.0)
        self.assertEqual(metrics["validation_loss"], 6.0)
        self.assertTrue((target/"resume.json").is_file())
        best = self.root / "early-step-1"
        with (best/"run.json").open() as stream:
            best_metrics = json.load(stream)["metrics"]
        self.assertEqual(best_metrics["validation_loss"], 4.0)
        self.assertFalse((self.root/"early-step-4").exists())
        with self.assertRaises(ValueError):
            fit(self.data, self.root/"invalid", 3, every=0, patience=1)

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
        self.assertEqual(sum(results[k]["total"] for k in ("fa", "en", "code")), 84)
        self.assertEqual(results["familiar"]["total"], 36)
        seen = {r["turns"][0] for r in read_rows(self.data, "train")}
        self.assertTrue(all(r["turns"][0] not in seen for r in familiar()))
        print("PHX_MINI_V2", json.dumps([metrics, results, benchmark(run)]))
        self.assertEqual(results["train_recall"]["total"], 36)
        continued = self.root / "continued"
        later = fit(self.data, continued, 400, resume=run)
        self.assertEqual(later["steps"], 600)
        print("PHX_CONTINUED", json.dumps([later, assess(continued, self.data)]))
        if shutil.which("g++"):
            self.check_native(run)

    def test_expanded_data_and_comparable_experiment(self):
        expanded = self.root / "expanded"
        manifest = prepare(expanded, version=3)
        self.assertEqual(manifest["source"], "phoenix-synthetic-v3")
        self.assertEqual(manifest["files"]["train"]["examples"], 816)
        self.assertEqual(manifest["files"]["val"]["examples"], 120)
        # Freeze every V2 held-out record. No selection using these answers.
        for lang in ("fa", "en", "code"):
            key = "heldout-" + lang
            self.assertEqual(manifest["files"][key], self.meta["files"][key])
        seen = {tuple(r["turns"][::2]) for r in read_rows(expanded, "train")}
        self.assertTrue(all(tuple(r["turns"][::2]) not in seen for r in familiar()))
        run = self.root / "expanded-run"
        metrics = fit(expanded, run, 200)
        results = assess(run, expanded)
        self.assertEqual(sum(results[k]["total"] for k in ("fa", "en", "code")), 84)
        self.assertEqual(results["familiar"]["total"], 36)
        print("PHX_MINI_V3", json.dumps([metrics, results]))
        cmd = [sys.executable, "-m", "phoenix_model.mini_chat", "--run", str(run),
               "--language", "fa", "--max-new-tokens", "16", "--confirm-experimental"]
        output = subprocess.check_output(cmd, input="سلام", text=True, encoding="utf-8")
        preview = json.loads(output)
        self.assertTrue(preview["experimental"])
        self.assertIn(preview["status"], ("complete", "invalid", "incomplete"))
        self.assertLessEqual(preview["generated_tokens"], 16)
        # Exercise the real client against the same temporary V3 run and budget.
        client = Path(__file__).resolve().parents[2] / "phoenix-client" / "main_client.py"
        check = subprocess.run([sys.executable, str(client), "mini", "ask", "--run",
                                str(run), "--confirm-experimental"], input="سلام".encode(),
                               capture_output=True, timeout=30)
        response = json.loads(check.stdout)
        self.assertEqual(response["answer"], preview["answer"])
        if preview["status"] == "complete":
            self.assertEqual(response["source"], "experimental_mini")
            self.assertEqual(check.returncode, 0)
        else:
            self.assertEqual(response["source"], "unavailable")
            self.assertEqual(response["error"], preview["status"])
            self.assertEqual(check.returncode, 2)
        print("CLIENT_V3_SMOKE", response["source"], preview["status"])
        self.assertNotEqual(subprocess.run(cmd, input="", text=True, capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run(cmd[:-1], input="hello", text=True, capture_output=True).returncode, 0)

    def test_preview_output_validation(self):
        tok = ByteTokenizer()
        model = PhoenixTransformer(ModelConfig.mini()).eval()
        def fake_generate(prefix, **settings):
            self.assertEqual(tok.decode(prefix[0].tolist()), "User: Hello\nAssistant: ")
            self.assertLessEqual(settings["max_new_tokens"], 64)
            return torch.cat((prefix, torch.tensor([[79, 75, tok.EOS]])), dim=1)
        with patch.object(model, "generate", side_effect=fake_generate):
            report = answer(model, tok, "Hello", "en")
            self.assertEqual(report["answer"], "OK")
            self.assertTrue(report["experimental"])
            self.assertEqual(report["status"], "complete")
        for tail, status in (([79], "incomplete"), ([tok.BOS, 79, tok.EOS], "invalid"),
                             ([27, tok.EOS], "invalid"), ([tok.EOS], "invalid")):
            with patch.object(model, "generate", side_effect=lambda p, **kw: torch.cat((p, torch.tensor([tail])), dim=1)):
                report = answer(model, tok, "Hello", "en")
                self.assertEqual(report["status"], status)
                self.assertIsNone(report["answer"])
        with self.assertRaises(ValueError):
            answer(model, tok, "x" * 2000, "en")
        with self.assertRaises(ValueError):
            answer(model, tok, "Hello", "en", 65)

    def test_shuffled_short_batch(self):
        from phoenix_model.mini import batch

        train = read_rows(self.data, "train")[:8]
        val = read_rows(self.data, "val")[:1]
        with patch("phoenix_model.mini.read_rows", side_effect=[train, val]), \
                patch("phoenix_model.mini.validation", return_value=1.), \
                patch("phoenix_model.mini.batch", wraps=batch) as batches:
            stats = fit(self.data, self.root/"epoch", 4, shuffle=True)
        self.assertEqual(stats["examples"], 16)
        groups = [call.args[0] for call in batches.call_args_list]
        self.assertEqual(list(map(len, groups)), [6, 2, 6, 2])
        first, second = [{id(x) for x in groups[i]+groups[i+1]} for i in (0, 2)]
        self.assertEqual(len(first), 8)
        self.assertEqual(first, second)

    def test_wide_shuffle_resume(self):
        from phoenix_model.mini_chat import load_mini

        full, chunk, resumed = (self.root / name for name in ("full", "chunk", "resumed"))
        options = dict(profile="wide", shuffle=True, seed=173)
        fit(self.data, full, 4, **options)
        fit(self.data, chunk, 2, **options)
        fit(self.data, resumed, 2, chunk, **options)
        for name in ("model.safetensors", "adam.safetensors"):
            a, b = load_file(str(full/name)), load_file(str(resumed/name))
            self.assertEqual(a.keys(), b.keys())
            for key in a:
                self.assertTrue(torch.equal(a[key], b[key]), key)
        for mismatch in (dict(options, profile="mini"), dict(options, shuffle=False)):
            with self.assertRaises(ValueError):
                fit(self.data, self.root/"wrong", 1, chunk, **mismatch)
        model, tok = load_mini(full)
        self.assertEqual(model.config.width, 192)
        question = "سلام فونیکس"
        client = Path(__file__).resolve().parents[2]/"phoenix-client"/"main_client.py"
        result = subprocess.run([sys.executable, str(client), "mini", "ask", "--run",
                                 str(full), "--confirm-experimental"], input=question.encode(),
                                capture_output=True, timeout=30)
        expected = answer(model, tok, question, "fa", max_new_tokens=16)
        self.assertEqual(result.returncode, 0 if expected["answer"] else 2)
        response = json.loads(result.stdout)
        self.assertEqual(response["answer"], expected["answer"])
        self.assertTrue(response["experimental"])
        if shutil.which("g++"):
            self.check_native(full, wide=True)

    def check_native(self, run, wide=False):
        exe = self.root / "predict"
        path = self.root / "weights.phm"
        source = Path(__file__).resolve().parents[1] / "native" / "mini.cpp"
        flags = ["-DPHOENIX_WIDE"] if wide else []
        subprocess.run(["g++", "-O3", "-std=c++17", *flags, str(source), "-o", str(exe)], check=True)
        model, tok = restore(run)
        prompts = [[tok.BOS], [tok.BOS, 5, 6, 259, 17],
                   [tok.BOS] + tok.encode("کاربر: رنگ آسمان چیست؟", boundaries=False)]
        baseline = [model(torch.tensor([ids]))[0][0,-1].detach() for ids in prompts]
        size = pack(model, path, reference=True)
        raw = (run/"model.safetensors").stat().st_size
        self.assertLess(size, raw // 3)
        errors = []
        for ids, original in zip(prompts, baseline):
            output = subprocess.check_output([str(exe), str(path), *map(str, ids)], text=True)
            logits = torch.tensor([float(x) for x in output.split()])
            ref = model(torch.tensor([ids]))[0][0,-1].detach()
            torch.testing.assert_close(logits, ref, rtol=0.0002, atol=0.0002)
            errors.append(float((original-logits).abs().max()))
        print("PHX_PACK", raw, size, "max_logit_error_vs_fp32", max(errors))
        for bad in ("-1", str(tok.VOCAB_SIZE), "256invalid"):
            self.assertNotEqual(subprocess.run([str(exe), str(path), bad]).returncode, 0)
        blob = path.read_bytes()
        self.assertEqual(blob[:4], b"PHW1" if wide else b"PHM1")
        path.write_bytes((b"PHM1" if wide else b"PHW1") + blob[4:])
        self.assertNotEqual(subprocess.run([str(exe), str(path), "256"]).returncode, 0)
        path.write_bytes(blob[:-1])
        self.assertNotEqual(subprocess.run([str(exe), str(path), "256"]).returncode, 0)
