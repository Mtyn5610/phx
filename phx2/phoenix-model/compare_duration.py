"""Fixed CPU study, no external inputs or saved weights."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from prepare_mini import prepare

STEPS = 200
INTERVAL = 50


def select(root, name, augmented, *, cap_duration=False, seed=42, objective="token"):
    from phoenix_model.mini import fit

    start = perf_counter()
    data, run = root / (name + "-data"), root / name
    manifest = prepare(data, 3, durations=augmented, duration_validation=True)
    metrics = fit(data, run, STEPS, every=INTERVAL, cap_duration=cap_duration,
                  seed=seed, objective=objective)
    best = metrics["best_validation_step"]
    selected = run if best == STEPS else root / f"{name}-step-{best}"
    saved = json.loads((selected / "run.json").read_text())["metrics"]
    if saved["steps"] != best or saved["validation_loss"] != metrics["best_validation_loss"]:
        raise ValueError("Wrong validation checkpoint")
    report = dict(name=name, train=manifest["files"]["train"]["examples"],
                  validation=manifest["files"]["val"], spec=metrics["spec"],
                  selected=best, loss=saved["validation_loss"],
                  fit_seconds=round(perf_counter() - start, 3))
    return selected, data, report


def score(rows, predict):
    result = {}
    for group, question, expected in rows:
        counts = result.setdefault(group, dict(exact=0, total=0, abstained=0))
        value = predict(question)
        counts["total"] += 1
        counts["abstained"] += int(value is None)
        counts["exact"] += int(value == expected)
    return result


def compare(root):
    start = perf_counter()
    runs = [select(root, "v3", False), select(root, "duration", True)]
    if runs[0][2]["validation"] != runs[1][2]["validation"]:
        raise ValueError("Mismatched validation sets")

    # Both choices are locked before accessing final examples.
    from duration import total
    from duration_final import cases
    from phoenix_model.answers import assess, normalized
    from phoenix_model.mini_chat import load_mini, answer

    print("FINAL_V1 rule", json.dumps(score(cases(), total)), flush=True)
    for path, data, report in runs:
        then = perf_counter()
        model, tok = load_mini(path)

        def predict(question):
            reply = answer(model, tok, question, "fa", 16)["answer"]
            return normalized(reply) if reply is not None else None

        report["final_v1"] = score(cases(), predict)
        report["domains"] = assess(path, data)
        report["eval_seconds"] = round(perf_counter() - then, 3)
        print("FINAL_V1 neural", json.dumps(report, allow_nan=False), flush=True)
    print("FINAL_V1 seconds", round(perf_counter() - start, 3))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        compare(Path(tmp))
