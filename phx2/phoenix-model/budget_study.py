"""Paired, bounded V3 learning curves. No final evaluation or weight export."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from completion_study import development
from prepare_mini import prepare

SEEDS = (42, 173)
STEPS = (200, 400, 600, 800)
TASKS = ("parity", "duration", "range", "volume_reason", "double_reason", "bool_reason")


def decision(curve):
    base = curve[0]
    longer = min(curve[1:], key=lambda r: (r["val_loss"], r["step"]))
    a, b = base["dev"], longer["dev"]
    eligible = (longer["val_loss"] <= base["val_loss"]
                and b["all"]["exact"] >= a["all"]["exact"] + 4
                and sum(b[t]["exact"] > a[t]["exact"] for t in TASKS) >= 2
                and all(b[t]["exact"] >= a[t]["exact"] for t in TASKS)
                and all(b[g]["complete"] >= a[g]["complete"] for g in ("short", "long"))
                and longer["validation"]["exact"] >= base["validation"]["exact"]
                and longer["validation"]["complete"] >= base["validation"]["complete"] - 2)
    return longer["step"], eligible


def generate_scores(model, tok, rows):
    import torch
    from phoenix_model.answers import normalized
    from phoenix_model.mini import prompt
    from phoenix_model.mini_chat import has_control

    scores = Counter()
    for row in rows:
        prefix = [tok.BOS] + tok.encode(prompt(row), boundaries=False)
        limit = min(64, model.config.context - len(prefix))
        ids = model.generate(torch.tensor([prefix]), max_new_tokens=limit, eos_id=tok.EOS,
                             preallocate=True)[0, len(prefix):].tolist()
        text = tok.decode(ids)
        valid = bool(ids and ids[-1] == tok.EOS and tok.BOS not in ids and text.strip()
                     and not has_control(text) and "\ufffd" not in text)
        scores.update(n=1, complete=int(valid), tokens=len(ids),
                      exact=int(valid and normalized(text) == normalized(row["turns"][-1])))
    return dict(scores)


def cli_check(path, model, tok):
    from phoenix_model.mini_chat import answer
    question = "سلام فونیکس"
    proc = subprocess.run([sys.executable, "-m", "phoenix_model.mini_chat", "--run", str(path),
                           "--language", "fa", "--confirm-experimental"],
                          input=question.encode(), capture_output=True, check=True, timeout=30)
    reply = json.loads(proc.stdout)
    if reply != answer(model, tok, question, "fa"):
        raise RuntimeError("Resumed checkpoint CLI mismatch")
    return reply["status"]


def study(root):
    import resource
    import torch
    from phoenix_model.mini import BATCH, encode, fit, read_rows, validation
    from phoenix_model.mini_chat import load_mini

    start = perf_counter()
    data = root / "v3"
    prepare(data, 3)
    train, val = (read_rows(data, name) for name in ("train", "val"))
    recall = [r for family in ("parity", "caps", "range")
              for r in [x for x in train if x["family"] == family][:12]]
    outcomes = []
    for seed in SEEDS:
        previous = None
        curve = []
        seen = set()
        sampler = torch.Generator().manual_seed(seed)
        for step in STEPS:
            path = root / f"seed-{seed}-{step}"
            then = perf_counter()
            metrics = fit(data, path, 200, resume=previous, seed=seed)
            seconds = perf_counter() - then
            if metrics["steps"] != step or metrics["duration_draws"]:
                raise RuntimeError("Unexpected training trajectory")
            previous = path
            for _ in range(200):
                seen.update(torch.randint(len(train), (BATCH,), generator=sampler).tolist())
            model, tok = load_mini(path)
            loss = validation(model, [encode(r, tok, model.config.context) for r in train])
            model.eval()
            memorized = generate_scores(model, tok, recall)
            then = perf_counter()
            valid = generate_scores(model, tok, val)
            decode_seconds = perf_counter() - then
            counts, _ = development(path, data)
            report = dict(seed=seed, step=step, train_loss=loss, val_loss=metrics["validation_loss"],
                          unique_train=len(seen), recall=memorized, validation=valid,
                          chunk_seconds=round(seconds, 3), val_tokens_s=round(valid["tokens"]/decode_seconds, 1),
                          dev={g: {k: c[k] for k in ("exact", "complete", "n")} for g, c in counts.items()})
            if step == STEPS[-1]:
                report["cli"] = cli_check(path, model, tok)
            if step == STEPS[0]:
                report["spec"] = metrics["spec"]
            curve.append(report)
            print("BUDGET", json.dumps(report, allow_nan=False), flush=True)
        outcomes.append(decision(curve))
    print("BUDGET_RESULT", json.dumps(dict(selections=outcomes, eligible=all(ok for _, ok in outcomes),
          seconds=round(perf_counter()-start, 3), peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          cli_peak_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        study(Path(tmp))
