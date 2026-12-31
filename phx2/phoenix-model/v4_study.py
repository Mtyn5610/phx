"""Target-token matched development comparison. Never score final data."""
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from completion_study import development
import prepare_mini
import prepare_v4


def plan(data, seed, target=None):
    import torch
    from phoenix_model.mini import read_rows, prompt, ByteBPETokenizer, BATCH

    rows = read_rows(data, "train")
    text = "\n".join(prompt(r)+r["turns"][-1] for r in rows)
    tok = ByteBPETokenizer.train(text)
    lengths = [len(tok.encode(r["turns"][-1], boundaries=False))+1 for r in rows]
    rng = torch.Generator().manual_seed(seed)
    tokens = 0
    for step in range(1, 601):
        previous = tokens
        tokens += sum(lengths[i] for i in torch.randint(len(rows), (BATCH,), generator=rng).tolist())
        if target is None and step == 200:
            return step, tokens
        if target and tokens >= target:
            return min(((step-1, previous), (step, tokens)), key=lambda p: abs(p[1]-target))
    raise ValueError("Budget cannot be matched")


def trial(data, dev, path, seed, target):
    from phoenix_model.mini_chat import load_mini, answer
    from phoenix_model.answers import normalized

    steps, tokens = plan(data, seed, target)
    start = perf_counter()
    cmd = [sys.executable, "-m", "phoenix_model.mini", "--data", str(data), "--output", str(path),
           "--seed", str(seed), "--steps", str(steps), "--every", "0", "--confirm-authorized-data"]
    metrics = json.loads(subprocess.check_output(cmd, timeout=100))
    elapsed = perf_counter()-start
    if metrics["target_tokens"] != tokens or (target and abs(tokens-target) > target*.01):
        raise ValueError("Unmatched budget")
    model, tok = load_mini(path)
    q = "سلام فونیکس"
    output = subprocess.check_output([sys.executable, "-m", "phoenix_model.mini_chat",
        "--run", str(path), "--language", "fa", "--confirm-experimental"], input=q.encode(), timeout=30)
    if json.loads(output) != answer(model, tok, q, "fa"):
        raise RuntimeError("CLI mismatch")
    scores = {}
    for row in dev:
        question, expected = row["turns"]
        reply = answer(model, tok, question, row["language"])["answer"]
        for group in ("all", row["family"].split("-")[0], row["language"]):
            counts = scores.setdefault(group, [0, 0, 0])
            counts[0] += int(normalized(reply or "") == normalized(expected))
            counts[1] += int(reply is not None)
            counts[2] += 1
    old, _ = development(path, data)
    scores["legacy"] = [old["all"][k] for k in ("exact", "complete", "n")]
    print("V4_TRIAL", seed, path.name, steps, tokens, round(elapsed, 2), json.dumps(scores), flush=True)
    return tokens, scores


def passes(a, b):
    return (b["all"][0] >= a["all"][0]+8 and b["all"][1] >= a["all"][1]-2
            and sum(b[d][0] > a[d][0] for d in prepare_v4.DOMAINS) >= 3
            and all(b[d][0] >= a[d][0] for d in ("fa", "en", "legacy"))
            and b["legacy"][1] >= a["legacy"][1]-1)


def study(root):
    import torch
    from phoenix_model.mini import read_rows
    torch.set_num_threads(2)
    start = perf_counter()
    base, candidate = root/"base", root/"candidate"
    prepare_mini.prepare(base, 3)
    prepare_v4.prepare(candidate)
    dev = read_rows(candidate, "dev")
    results = []
    for seed in (42, 173):
        tokens, a = trial(base, dev, root/f"v3-{seed}", seed, None)
        _, b = trial(candidate, dev, root/f"v4-{seed}", seed, tokens)
        results.append(passes(a, b))
    print("V4_RESULT", results, round(perf_counter()-start, 2),
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        study(Path(tmp))
