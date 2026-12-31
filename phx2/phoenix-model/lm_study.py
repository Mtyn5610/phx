"""Linux CPU only. All weights local to a temporary directory."""
from dataclasses import replace
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import torch
import notebooks
import prepare_v4
from completion_study import development
from phoenix_model.answers import normalized
from phoenix_model.mini import (ByteBPETokenizer, ModelConfig, PhoenixTransformer,
                                fit, prompt, read_rows, save_run)
from phoenix_model.mini_chat import answer, load_mini
from v4_study import passes


def warm(tokens, tok, seed, dest):
    torch.manual_seed(seed)
    model = PhoenixTransformer(replace(ModelConfig.mini(), vocab_size=tok.VOCAB_SIZE))
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0003, weight_decay=.01)
    ids = torch.tensor(tokens)
    total = 0
    for start in range(0, len(ids)-1, 768):
        part = ids[start:start+769]
        size = len(part)-1
        batch = (size+127)//128
        pad = torch.nn.functional.pad
        x = pad(part[:-1], (0, batch*128-size)).view(batch,128)
        y = pad(part[1:], (0, batch*128-size), value=-100).view(batch,128)
        optimizer.zero_grad(set_to_none=True)
        loss = model(x,y)[1]
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
        optimizer.step()
        total += size
    save_run(dest, model, dict(seed=seed, positions=total), tokenizer=tok)


def trial(root, arm, seed):
    torch.set_num_threads(2)
    start, cpu = perf_counter(), process_time()
    data, path = root/"data", root/f"{arm}-{seed}"
    train, dev = read_rows(data, "train"), read_rows(data, "dev")
    text = "\n".join(prompt(r)+r["turns"][1] for r in train)
    tok = ByteBPETokenizer.train(text)
    notes = notebooks.audit(tok, dev)
    if not 100000 <= len(notes) <= 300000:
        raise ValueError("Outside budget")
    lm = None
    begin = perf_counter()
    if arm != "base":
        lm = root/(path.name+"-lm")
        tokens = notes if arm == "notes" else tok.encode(text)[:len(notes)]
        if len(tokens) != len(notes):
            raise ValueError("Control too short")
        warm(tokens, tok, seed, lm)
    middle = perf_counter()
    metrics = fit(data, path, 534, seed=seed, shuffle=True, lm_run=lm)
    end = perf_counter()
    model, tok = load_mini(path)
    q = "سلام فونیکس"
    cmd = [sys.executable, "-m", "phoenix_model.mini_chat", "--run", str(path),
           "--language", "fa", "--confirm-experimental"]
    if json.loads(subprocess.check_output(cmd, input=q.encode(), timeout=25)) != answer(model,tok,q,"fa"):
        raise RuntimeError("CLI mismatch")
    scores, times = {}, []
    for row in dev:
        question, expected = row["turns"]
        t = perf_counter()
        reply = answer(model, tok, question, row["language"])["answer"]
        times.append((perf_counter()-t)*1000)
        for key in ("all", row["family"].split("-")[0], row["language"]):
            v = scores.setdefault(key, [0,0,0])
            v[0] += normalized(reply or "") == normalized(expected)
            v[1] += reply is not None
            v[2] += 1
    legacy, _ = development(path, data)
    scores["legacy"] = [legacy["all"][k] for k in ("exact","complete","n")]
    return dict(seed=seed, arm=arm, scores=scores, p95=round(sorted(times)[113],2),
                lm=len(notes)-1 if lm else 0, inputs=metrics["input_tokens"],
                targets=metrics["target_tokens"], val=round(metrics["validation_loss"],4),
                warm_s=round(middle-begin,2), fit_s=round(end-middle,2),
                wall=round(perf_counter()-start,2), cpu=round(process_time()-cpu,2),
                kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def study(root):
    prepare_v4.prepare(root/"data")
    for seed in (42,173):
        results = []
        for arm in ("base","control","notes"):
            raw = subprocess.check_output([sys.executable, __file__, str(root), arm, str(seed)],
                                          timeout=900, text=True)
            print(raw, flush=True)
            results.append(json.loads(raw.splitlines()[-1]))
        b = results[-1]
        if len({(a["inputs"],a["targets"]) for a in results}) != 1 or b["lm"] != results[1]["lm"]:
            raise ValueError("Different budgets")
        accepted = (b["kib"] < 1024**2 and b["p95"] <= min(250,2*results[0]["p95"])
                    and all(passes(a["scores"],b["scores"]) and
                            all(b["scores"][d][0] >= a["scores"][d][0] for d in prepare_v4.DOMAINS)
                            for a in results[:2]))
        print("ACCEPT", seed, accepted, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as tmp:
            study(Path(tmp))
    else:
        resource.setrlimit(resource.RLIMIT_CPU, (900,900))
        print(json.dumps(trial(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))))
