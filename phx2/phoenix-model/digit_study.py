"""Synthetic probes and paired fixed-step V3 trials. No held-out scoring."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from completion_study import development
from prepare_mini import prepare

PROBES = {
    "en": "A new lantern lights the alley.",
    "fa": "فانوس تازه کوچه را روشن کرد.",
    "zwnj": "می‌روم کتاب‌هایم را بیاورم.",
    "space": "می روم کتاب هایم را بیاورم.",
    "persian": "کیف کوچک", "arabic": "كيف كوچك",
    "latin_digits": "5983472016", "fa_digits": "۵۹۸۳۴۷۲۰۱۶", "ar_digits": "٥٩٨٣٤٧٢٠١٦",
}


def audit(tok, training):
    seen = set(tok.encode(training, boundaries=False))
    report = {}
    for group, text in PROBES.items():
        ids = tok.encode(text, boundaries=False)
        if tok.decode(ids, errors="strict") != text:
            raise ValueError("Lossy representation")
        report[group] = dict(chars=len(text), tokens=len(ids), ratio=round(len(ids)/len(text), 3),
                             seen=sum(i in seen for i in ids),
                             fragments=sum("\ufffd" in tok.decode([i]) for i in ids))
    return report


def eligible(base, trial):
    tasks = set(base) - {"all", "short", "long"}
    return (trial["all"]["exact"] >= base["all"]["exact"] + 4
            and sum(trial[t]["exact"] > base[t]["exact"] for t in tasks) >= 2
            and all(trial[t]["exact"] >= base[t]["exact"] for t in tasks)
            and all(trial[t]["complete"] >= base[t]["complete"] for t in ("short", "long")))


def study(root):
    import resource
    import torch
    from phoenix_model.mini import read_rows, prompt
    from phoenix_model.mini_chat import load_mini, answer

    torch.set_num_threads(2)
    start = perf_counter()
    data = root/"data"
    prepare(data, 3)
    training = "\n".join(prompt(r) + r["turns"][-1] for r in read_rows(data, "train"))
    gains = []
    for seed in (42, 173):
        pair = []
        for policy in ("default", "digits-v1"):
            run = root/f"{seed}-{policy}"
            then = perf_counter()
            command = [sys.executable, "-m", "phoenix_model.mini", "--data", str(data),
                       "--output", str(run), "--steps", "200", "--every", "0",
                       "--seed", str(seed), "--digit-policy", policy, "--confirm-authorized-data"]
            metrics = json.loads(subprocess.check_output(command, timeout=90))
            elapsed = perf_counter() - then
            model, tok = load_mini(run)
            if tok.VOCAB_SIZE != 512 or metrics["parameters"] != 853120:
                raise ValueError("Capacity drift")
            if seed == 42:
                print("AUDIT", policy, json.dumps(audit(tok, training)))
            q = "شناسه ۵۹۸۳۴۷ را بخوان."
            raw = subprocess.check_output([sys.executable, "-m", "phoenix_model.mini_chat",
                "--run", str(run), "--language", "fa", "--confirm-experimental"],
                input=q.encode(), timeout=30)
            if json.loads(raw) != answer(model, tok, q, "fa"):
                raise RuntimeError("CLI mismatch")
            counts, _ = development(run, data)
            pair.append(counts)
            print("DIGIT", seed, policy, round(elapsed, 3), metrics["target_tokens"],
                  json.dumps({k: [v["exact"], v["complete"]] for k, v in counts.items()}), flush=True)
        gains.append(eligible(*pair))
    print("DIGIT_RESULT", gains, round(perf_counter()-start, 3),
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        study(Path(tmp))
