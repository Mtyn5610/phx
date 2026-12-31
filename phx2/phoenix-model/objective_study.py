"""Paired V3 development study. No final benchmark access."""
import json
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter

from compare_duration import select, STEPS
from completion_study import development

SEEDS = (42, 173)
TASKS = ("parity", "duration", "range", "volume_reason", "double_reason", "bool_reason")


def gain(base, candidate):
    return (candidate["all"]["exact"] >= base["all"]["exact"] + 4
            and sum(candidate[t]["exact"] > base[t]["exact"] for t in TASKS) >= 2
            and all(candidate[g]["complete"] >= base[g]["complete"] for g in ("short", "long")))


def weights(path, data, seed):
    """Replay only the independent batch RNG for the full 200 steps."""
    import torch
    from phoenix_model.mini import BATCH, read_rows
    from phoenix_model.mini_chat import load_mini

    _, tok = load_mini(path)
    lengths = torch.tensor([1 + len(tok.encode(row["turns"][-1], boundaries=False))
                            for row in read_rows(data, "train")])
    rng = torch.Generator().manual_seed(seed)
    draws = torch.stack([torch.randint(len(lengths), (BATCH,), generator=rng) for _ in range(STEPS)])
    sizes = lengths[draws]
    long = sizes >= 12
    return dict(example_share=long.float().mean().item(),
                token_share=((sizes * long).sum(1) / sizes.sum(1)).mean().item())


def study(root):
    start = perf_counter()
    gains = []
    dataset = None
    for seed in SEEDS:
        pair = []
        for objective in ("token", "example"):
            path, data, report = select(root, f"{objective}-{seed}", False,
                                        seed=seed, objective=objective)
            spec = report["spec"]
            if dataset is not None and spec["dataset"] != dataset:
                raise ValueError("Data drift")
            dataset = spec["dataset"]
            if objective == "token":
                print("WEIGHTS", seed, json.dumps(weights(path, data, seed)))
            then = perf_counter()
            counts, _ = development(path, data)
            pair.append(counts)
            report["dev_seconds"] = round(perf_counter() - then, 3)
            report["all"] = counts["all"]
            report["exact_complete_n"] = {t: [counts[t][k] for k in ("exact", "complete", "n")]
                                          for t in (*TASKS, "short", "long")}
            print("PAIRED", json.dumps(report, allow_nan=False), flush=True)
        gains.append(gain(*pair))
    print("DECISION", "eligible for fresh evaluation" if all(gains) else "retain V3",
          "seconds", round(perf_counter()-start, 3), "Linux peak KiB",
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        study(Path(tmp))
