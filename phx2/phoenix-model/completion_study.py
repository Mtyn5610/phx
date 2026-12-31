"""One CPU ablation. Keep the reference unless development gains are broad."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from compare_duration import select, score
from completion_dev import items


class Trace:
    """Observe actual generated tokens without changing the preview's checks."""
    def __init__(self, model):
        self.model = model
        self.config = model.config

    def generate(self, prefix, **kwargs):
        output = self.model.generate(prefix, **kwargs)
        self.ids = output[0, prefix.shape[1]:].tolist()
        return output


def development(path, data):
    from phoenix_model.answers import normalized
    from phoenix_model.mini import read_rows
    from phoenix_model.mini_chat import answer, load_mini

    model, tok = load_mini(path)
    trace = Trace(model)
    targets = Counter()
    rows = read_rows(data, "train")
    for row in rows:
        targets.update(tok.encode(row["turns"][-1], boundaries=False))
    counts = defaultdict(Counter)
    for task, lang, question, expected in items():
        result = answer(trace, tok, question, lang)
        ids = trace.ids
        target = Counter(tok.encode(expected, boundaries=False))
        status = result["status"]
        stats = Counter(n=1, eos=int(ids[-1:] == [tok.EOS]), tokens=len(ids),
                        complete=int(status == "complete"), invalid=int(status == "invalid"),
                        incomplete=int(status == "incomplete"),
                        exact=int(normalized(result["answer"] or "") == normalized(expected)),
                        repeated_tail=int(len(ids) >= 8 and ids[-4:] == ids[-8:-4]),
                        reference=sum(target.values()),
                        seen=sum(n for t, n in target.items() if t in targets),
                        overlap=sum((Counter(ids) & target).values()))
        for group in (task, "long" if task.endswith("_reason") else "short", "all"):
            counts[group].update(stats)
    for stats in counts.values():
        stats["mean_tokens"] = round(stats["tokens"] / stats["n"], 2)
    return dict(counts), round(sum(targets.values()) / len(rows), 2)


def qualifies(candidate, base, augmented):
    # No credit for merely terminating sooner. Demand gains on multiple tasks.
    return (candidate["all"]["exact"] >= base["all"]["exact"] + 4
            and candidate["all"]["complete"] > augmented["all"]["complete"]
            and all(candidate[g]["complete"] >= base[g]["complete"] for g in ("short", "long"))
            and sum(candidate[t]["exact"] > base[t]["exact"] for t in base
                    if t not in ("short", "long", "all")) >= 2)


def run(root):
    import resource
    from phoenix_model.answers import assess, normalized
    from phoenix_model.mini_chat import answer, load_mini

    start = perf_counter()
    runs, results = {}, {}
    for name in ("v3", "duration", "capped"):
        path, data, report = select(root, name, name != "v3", cap_duration=name == "capped")
        if runs and report["validation"] != runs["v3"][2]["validation"]:
            raise ValueError("Validation drift")
        runs[name] = path, data, report
        metrics = json.loads((path / "run.json").read_text())["metrics"]
        draws = metrics["steps"] * metrics["spec"]["batch_size"]
        report.update(draws=draws, duration_draws=metrics["duration_draws"],
                      target_tokens=metrics["target_tokens"],
                      eos_share=round(draws / metrics["target_tokens"], 4))
        then = perf_counter()
        results[name], report["mean_train_answer_tokens"] = development(path, data)
        report["dev_seconds"] = round(perf_counter() - then, 3)
        print("EOS_DEV", json.dumps(report), flush=True)
        for group, stats in results[name].items():
            print("EOS_TASK", name, group, json.dumps(stats))

    chosen = "capped" if qualifies(results["capped"], results["v3"], results["duration"]) else "v3"
    print("EOS_LOCK", chosen, flush=True)
    path, data, _ = runs[chosen]
    model, tok = load_mini(path)
    _, lang, question, _ = next(items())
    cli = subprocess.run([sys.executable, "-m", "phoenix_model.mini_chat", "--run", str(path),
                          "--language", lang, "--confirm-experimental"], input=question.encode(),
                         capture_output=True, check=True, timeout=30)
    if json.loads(cli.stdout) != answer(model, tok, question, lang):
        raise RuntimeError("Preview CLI mismatch")

    from duration_final import cases

    def predict(q):
        reply = answer(model, tok, q, "fa", 16)["answer"]
        return normalized(reply) if reply is not None else None

    print("EOS_FINAL", json.dumps(dict(cli_verified=True, duration=score(cases(), predict),
                                      domains=assess(path, data))))
    print("EOS_COST", round(perf_counter() - start, 3), "seconds, Linux peak KiB",
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
