"""One V4 epoch per profile and seed. Development only, disposable runs."""
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import prepare_v4
from v4_study import passes


def trial(data, path, profile, seed):
    import torch
    from phoenix_model.answers import normalized
    from phoenix_model.mini import read_rows
    from phoenix_model.mini_chat import load_mini, answer
    from phoenix_model.pack import pack
    from completion_study import development

    torch.set_num_threads(2)
    start = perf_counter()
    cmd = [sys.executable, "-m", "phoenix_model.mini", "--data", str(data), "--output", str(path),
           "--profile", profile, "--shuffle", "--seed", str(seed), "--steps", "534", "--every", "0",
           "--confirm-authorized-data"]
    m = json.loads(subprocess.check_output(cmd, timeout=150))
    seconds = round(perf_counter()-start, 3)
    if m["examples"] != 3200 or len(read_rows(data, "train")) != 3200:
        raise ValueError("Unexpected epoch size")
    result = {k: m[k] for k in ("examples", "input_tokens", "target_tokens", "parameters", "validation_loss")}
    result.update(seed=seed, profile=profile, train_s=seconds,
                  train_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                  checkpoint_bytes=sum(p.stat().st_size for p in path.iterdir()),
                  fp32_bytes=(path/"model.safetensors").stat().st_size)
    model, tok = load_mini(path)
    q = "سلام فونیکس"
    cli = subprocess.check_output([sys.executable, "-m", "phoenix_model.mini_chat",
        "--run", str(path), "--language", "fa", "--confirm-experimental"], input=q.encode(), timeout=25)
    if json.loads(cli) != answer(model, tok, q, "fa"):
        raise RuntimeError("CLI mismatch")
    scores, times = {}, []
    for row in read_rows(data, "dev"):
        question, expected = row["turns"]
        start = perf_counter()
        reply = answer(model, tok, question, row["language"])["answer"]
        times.append((perf_counter()-start)*1000)
        for group in ("all", row["family"].split("-")[0], row["language"]):
            counts = scores.setdefault(group, [0, 0, 0])
            counts[0] += int(normalized(reply or "") == normalized(expected))
            counts[1] += int(reply is not None)
            counts[2] += 1
    old, _ = development(path, data)
    scores["legacy"] = [old["all"][k] for k in ("exact", "complete", "n")]
    result.update(scores=scores, p95_ms=round(sorted(times)[113], 3),
                  mean_ms=round(sum(times)/len(times), 3),
                  int8_bytes=pack(model, path/"preview.phm"),
                  eval_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return result


def study(root):
    start = perf_counter()
    data = root/"data"
    prepare_v4.prepare(data)
    for seed in (42, 173):
        pair = []
        for profile in ("mini", "wide"):
            cmd = [sys.executable, __file__, str(root), profile, str(seed)]
            row = json.loads(subprocess.check_output(cmd, timeout=210))
            print(json.dumps(row), flush=True)
            pair.append(row)
        a, b = pair
        if any(a[k] != b[k] for k in ("input_tokens", "target_tokens")):
            raise ValueError("Mismatched budget")
        accepted = (passes(a["scores"], b["scores"])
                    and all(b["scores"][k][0] >= a["scores"][k][0] for k in prepare_v4.DOMAINS)
                    and b["train_s"] <= 3*a["train_s"] and b["p95_ms"] <= 250
                    and max(b["train_kib"], b["eval_kib"]) <= 1024**2)
        print("PASS", seed, accepted, flush=True)
    print("SECONDS", round(perf_counter()-start, 2))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as tmp:
            study(Path(tmp))
    else:
        root, profile, seed = sys.argv[1:]
        print(json.dumps(trial(Path(root)/"data", Path(root)/f"{profile}-{seed}", profile, int(seed))))
