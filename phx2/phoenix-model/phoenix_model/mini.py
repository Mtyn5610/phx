"""Small CPU instruction experiment. Resume only trusted local checkpoints."""
import argparse
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import torch
from safetensors.torch import load_file, save_file

from . import ByteBPETokenizer, ModelConfig, PhoenixTransformer
from .evaluate import digest, restore
from .train import read_text, save_run

BATCH = 6
LR = 0.001
VERSION = "mini-adamw-v1"


def read_rows(data, split):
    text = read_text(data / (split + ".jsonl"))
    metadata = json.loads(read_text(data / "manifest.json"))
    info = metadata["files"][split]
    if hashlib.sha256(text.encode()).hexdigest() != info["sha256"]:
        raise ValueError("Dataset digest mismatch")
    rows = [json.loads(line) for line in text.splitlines()]
    if not rows or len(rows) != info["examples"]:
        raise ValueError("Unexpected number of examples")
    for row in rows:
        turns = row["turns"]
        if (metadata["families"][row["family"]] != split
                or row["language"] not in ("fa", "en", "code")
                or not isinstance(turns, list) or not turns or len(turns) % 2
                or not all(isinstance(t, str) and t.strip() for t in turns)):
            raise ValueError("Invalid example")
    return rows


def prompt(row):
    roles = ("کاربر", "دستیار") if row["language"] == "fa" else ("User", "Assistant")
    return "".join(f"{roles[i%2]}: {t}\n" for i, t in enumerate(row["turns"][:-1])) + roles[1] + ": "


def encode(row, tok, context):
    prefix = [tok.BOS] + tok.encode(prompt(row), boundaries=False)
    answer = tok.encode(row["turns"][-1], boundaries=False) + [tok.EOS]
    if len(prefix) + len(answer) - 1 > context:
        raise ValueError("Example exceeds context")
    return (torch.tensor(prefix + answer[:-1]),
            torch.tensor([-100] * (len(prefix)-1) + answer))


def batch(rows):
    x, y = zip(*rows)
    pad = torch.nn.utils.rnn.pad_sequence
    return pad(x, batch_first=True), pad(y, batch_first=True, padding_value=-100)


@torch.no_grad()
def validation(model, rows):
    model.eval()
    total = count = 0
    for start in range(0, len(rows), BATCH):
        x, y = batch(rows[start:start+BATCH])
        n = int((y != -100).sum())
        total += float(model(x, y)[1]) * n
        count += n
    model.train()
    if not math.isfinite(total):
        raise ValueError("Nonfinite validation loss")
    return total / count


def checkpoint(path, model, tok, optimizer, rng, metrics):
    if path.exists():
        raise FileExistsError(path)
    with TemporaryDirectory(dir=path.parent) as temp:
        stage = Path(temp) / "run"
        save_run(stage, model, metrics, tokenizer=tok)
        tensors = {"sampling": rng.get_state(), "cpu_rng": torch.get_rng_state()}
        for name, param in model.named_parameters():
            for key, tensor in optimizer.state[param].items():
                tensors[name + "/" + key] = tensor
        save_file(tensors, str(stage / "adam.safetensors"))
        (stage / "resume.json").write_text(json.dumps({
            "adam": digest(stage / "adam.safetensors"), "run": digest(stage / "run.json")
        }), encoding="utf-8")
        stage.rename(path)


def example_loss(logits, targets):
    """Mean of per-answer cross entropies, including EOS but excluding masked positions."""
    counts = targets.ne(-100).sum(dim=1)
    if (counts == 0).any():
        raise ValueError("Expected supervised tokens in every row")
    losses = torch.nn.functional.cross_entropy(logits.transpose(1, 2), targets, reduction="none")
    return (losses.sum(dim=1) / counts).mean()


def fit(data, output, steps, resume=None, every=0, patience=0, *, cap_duration=False,
        seed=42, objective="token", digit_policy="default", profile="mini", shuffle=False, lm_run=None):
    """Steps are additional steps; optional patience counts validation checks."""
    if (not 1 <= steps <= 100000 or every < 0 or patience < 0
            or (patience and not every) or output.exists() or not output.parent.is_dir()):
        raise ValueError("Expected bounded steps, valid validation interval and a fresh output directory")
    torch.set_num_threads(2)
    if type(seed) is not int or not 0 <= seed < 2**32 or objective not in ("token", "example"):
        raise ValueError("Invalid seed or training objective")
    torch.manual_seed(seed)
    rng = torch.Generator().manual_seed(seed)
    train = read_rows(data, "train")
    val = read_rows(data, "val")
    spec = dict(version=VERSION, dataset=digest(data/"manifest.json"), batch_size=BATCH,
                lr=LR, seed=seed, objective=objective, torch_version=str(torch.__version__))
    if profile not in ("mini", "wide") or (shuffle and cap_duration):
        raise ValueError("Invalid Mini profile or sampling combination")
    config = ModelConfig.mini_wide() if profile == "wide" else ModelConfig.mini()
    if profile != "mini":
        spec["profile"] = profile
    if shuffle:
        spec["sampling"] = "epoch-permutation-v1"
    if digit_policy != "default":
        spec["digit_policy"] = digit_policy
    if cap_duration:
        spec["sampling"] = "one-duration-per-six-v1"
        duration = [i for i, r in enumerate(train) if r["family"] == "duration-train"]
        other = [i for i, r in enumerate(train) if r["family"] != "duration-train"]
        if not duration or not other:
            raise ValueError("Expected duration and general training examples")
    start = 0
    if lm_run is not None:
        spec["lm_run"] = digest(lm_run/"run.json")
    if resume:
        checks = json.loads(read_text(resume/"resume.json"))
        if (digest(resume/"run.json") != checks["run"]
                or digest(resume/"adam.safetensors") != checks["adam"]):
            raise ValueError("Checkpoint mismatch")
        metrics = json.loads(read_text(resume/"run.json"))["metrics"]
        # Legacy runs always used seed 42 and token averaging.
        metrics["spec"].setdefault("seed", 42)
        metrics["spec"].setdefault("objective", "token")
        if metrics["spec"] != spec:
            raise ValueError("Different dataset or training settings")
        model, tok = restore(resume)
        start = metrics["steps"]
    else:
        text = "\n".join(prompt(r) + r["turns"][-1] for r in train)
        tok = ByteBPETokenizer.train(text, target_vocab_size=512, digit_policy=digit_policy)
        if lm_run is None:
            model = PhoenixTransformer(replace(config, vocab_size=tok.VOCAB_SIZE))
        else:
            model, source_tok = restore(lm_run)
            if source_tok.to_dict() != tok.to_dict():
                raise ValueError("Different LM tokenizer")
    if model.config != replace(config, vocab_size=tok.VOCAB_SIZE):
        raise ValueError("Checkpoint architecture mismatch")
    optimizer = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    if resume:
        state = load_file(str(resume/"adam.safetensors"))
        for name, param in model.named_parameters():
            optimizer.state[param] = {k: state[name+"/"+k] for k in ("step", "exp_avg", "exp_avg_sq")}
        rng.set_state(state["sampling"])
        torch.set_rng_state(state["cpu_rng"])
    duration_ids = {i for i, r in enumerate(train) if r["family"] == "duration-train"}
    train = [encode(r, tok, model.config.context) for r in train]
    val = [encode(r, tok, model.config.context) for r in val]
    if not resume:
        metrics = dict(spec=spec, parameters=sum(p.numel() for p in model.parameters()),
                       initial_validation_loss=validation(model, val))
    # The initial untrained model is not a saved checkpoint. Old checkpoints
    # without best metrics use their own observed validation loss as a baseline.
    best_loss = metrics.get("best_validation_loss", metrics.get("validation_loss", math.inf))
    best_step = metrics.get("best_validation_step", metrics.get("steps", 0))
    stale = 0
    model.train()
    epoch_steps = math.ceil(len(train) / BATCH)
    order = None
    for step in range(start+1, start+steps+1):
        if shuffle:
            epoch, offset = divmod(step - 1, epoch_steps)
            if order is None or offset == 0:
                # Rebuild the same permutation on a mid-epoch resume.
                generator = torch.Generator().manual_seed(seed + epoch)
                order = torch.randperm(len(train), generator=generator).tolist()
            ids = order[offset*BATCH:(offset+1)*BATCH]
        elif cap_duration:
            ids = [other[i] for i in torch.randint(len(other), (BATCH-1,), generator=rng).tolist()]
            ids.append(duration[torch.randint(len(duration), (1,), generator=rng).item()])
        else:
            ids = torch.randint(len(train), (BATCH,), generator=rng).tolist()
        x, y = batch([train[i] for i in ids])
        if shuffle:
            metrics["examples"] = metrics.get("examples", 0) + len(ids)
            metrics["input_tokens"] = metrics.get("input_tokens", 0) + sum(len(train[i][0]) for i in ids)
        metrics["duration_draws"] = metrics.get("duration_draws", 0) + sum(i in duration_ids for i in ids)
        metrics["target_tokens"] = metrics.get("target_tokens", 0) + int((y != -100).sum())
        optimizer.zero_grad(set_to_none=True)
        loss = model(x, y)[1] if objective == "token" else example_loss(model(x)[0], y)
        if not torch.isfinite(loss):
            raise ValueError("Nonfinite loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        final = step == start + steps
        if final or (every and step % every == 0):
            val_loss = validation(model, val)
            if val_loss < best_loss:
                best_loss, best_step, stale = val_loss, step, 0
            else:
                stale += 1
            stopped = bool(patience and stale >= patience and not final)
            dest = output if final or stopped else output.with_name(output.name + f"-step-{step}")
            metrics.update(steps=step, validation_loss=val_loss,
                           best_validation_loss=best_loss, best_validation_step=best_step,
                           stopped_early=stopped)
            checkpoint(dest, model, tok, optimizer, rng, metrics)
            if stopped:
                break
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--digit-policy", choices=("default", "digits-v1"), default="default")
    parser.add_argument("--profile", choices=("mini", "wide"), default="mini")
    parser.add_argument("--shuffle", action="store_true", help="Shuffle without replacement per epoch")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--objective", choices=("token", "example"), default="token")
    parser.add_argument("--lm-run", type=Path, help="Trusted local LM initialization; repeat for resume")
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--every", type=int, default=100)
    parser.add_argument("--patience", type=int, default=0,
                        help="Stop after this many validation checks without improvement (0 disables)")
    parser.add_argument("--confirm-authorized-data", action="store_true", required=True)
    args = parser.parse_args()
    print(json.dumps(fit(args.data, args.output, args.steps, args.resume, args.every, args.patience,
                         seed=args.seed, profile=args.profile, shuffle=args.shuffle, lm_run=args.lm_run,
                         objective=args.objective, digit_policy=args.digit_policy)))
