"""Offline evaluation of trusted Phoenix research runs on unseen documents."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import torch
from torch.nn import functional as F
from safetensors.torch import load_model

from .model import ModelConfig, PhoenixTransformer
from .tokenizer import ByteTokenizer, ByteBPETokenizer
from .train import read_text


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def restore(run):
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    if meta["format"] != "phoenix-scratch-v1":
        raise ValueError("Unsupported run format")
    cfg = ModelConfig(**meta["config"])
    if meta["tokenizer"] == ByteBPETokenizer.FORMAT:
        data = (run / "tokenizer.json").read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["tokenizer_sha256"]:
            raise ValueError("Tokenizer digest mismatch")
        tok = ByteBPETokenizer.from_dict(json.loads(data))
    elif meta["tokenizer"] == "utf8-byte-v1":
        tok = ByteTokenizer()
    else:
        raise ValueError("Unsupported tokenizer")
    if tok.VOCAB_SIZE != cfg.vocab_size:
        raise ValueError("Vocabulary mismatch")
    weights = run / "model.safetensors"
    if digest(weights) != meta["weights_sha256"]:
        raise ValueError("Weights digest mismatch")
    model = PhoenixTransformer(cfg)
    load_model(model, str(weights), strict=True)
    return model.eval(), tok


@torch.inference_mode()
def score(model, tokenizer, text):
    """Score each content token once with overlapping left context."""
    if model.training or not text:
        raise ValueError("Expected an eval model and nonempty text")
    content = tokenizer.encode(text, boundaries=False)
    tokens = torch.tensor([tokenizer.BOS, *content], dtype=torch.long,
                          device=model.embedding.weight.device)
    width = model.config.context
    stride = max(1, width // 2)
    total = 0.0
    count = 0
    while count < len(content):
        end = min(len(content), count + stride)
        start = max(0, end - width)
        logits, _ = model(tokens[start:end].unsqueeze(0))
        scores = logits[0, count - start:].float()
        targets = tokens[count + 1:end + 1]
        total += F.cross_entropy(scores, targets, reduction="sum").item()
        count = end
    if not math.isfinite(total):
        raise ValueError("Nonfinite evaluation loss")
    size = len(text.encode("utf-8"))
    return {"bytes": size, "tokens": count, "nats_per_token": total / count,
            "bits_per_byte": total / (size * math.log(2))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    for name in ("fa", "en", "code"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--confirm-authorized-data", action="store_true")
    args = parser.parse_args()
    if not args.confirm_authorized_data:
        parser.error("Use authorized held-out files only")
    torch.set_num_threads(2)
    model, tokenizer = restore(args.run)
    reports = {}
    seen = set()
    for name in ("fa", "en", "code"):
        text = read_text(getattr(args, name))
        checksum = hashlib.sha256(text.encode("utf-8")).digest()
        if checksum in seen:
            parser.error("Use distinct evaluation documents")
        seen.add(checksum)
        reports[name] = score(model, tokenizer, text)
    print(json.dumps(reports, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
