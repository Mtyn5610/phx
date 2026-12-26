"""Explicit local-only pretraining experiment on owner-authorized text.

No model downloads, user vault access, telemetry, network calls or production
activation. Train and validation data are supplied separately by the operator.
"""
import argparse
from dataclasses import asdict, replace
import hashlib
import json
import math
from pathlib import Path

import torch
from safetensors.torch import save_model
from .model import ModelConfig, PhoenixTransformer
from .tokenizer import ByteTokenizer, ByteBPETokenizer

MAX_CORPUS_BYTES = 16 * 1024 * 1024


def read_text(path: Path) -> str:
    with path.open("rb") as source:
        raw = source.read(MAX_CORPUS_BYTES + 1)
    if not raw or len(raw) > MAX_CORPUS_BYTES:
        raise ValueError("Expected bounded nonempty UTF-8 corpus")
    return raw.decode("utf-8", errors="strict")


def read_corpus(path: Path, tokenizer=None) -> torch.Tensor:
    tokenizer = tokenizer or ByteTokenizer()
    return torch.tensor(tokenizer.encode(read_text(path)), dtype=torch.long)


def batch(tokens, length, batch_size, generator, device):
    if tokens.ndim != 1 or tokens.dtype != torch.long or len(tokens) <= length:
        raise ValueError("Corpus needs more tokens than sequence length")
    starts = torch.randint(len(tokens) - length, (batch_size,), generator=generator)
    offsets = starts[:, None] + torch.arange(length)[None, :]
    return tokens[offsets].to(device), tokens[offsets + 1].to(device)


@torch.no_grad()
def evaluate(model, tokens, length, batch_size, device, *, seed=42, batches=4):
    was_training = model.training
    model.eval()
    generator = torch.Generator().manual_seed(seed)
    losses = []
    try:
        for _ in range(batches):
            x, y = batch(tokens, length, batch_size, generator, device)
            _, loss = model(x, y)
            losses.append(float(loss.item()))
    finally:
        model.train(was_training)
    return sum(losses) / len(losses)


def pretrain(config, train_tokens, validation_tokens, *, steps=30, length=64,
             batch_size=4, lr=3e-4, seed=42, device="cpu"):
    if (type(steps) is not int or not 1 <= steps <= 100_000
            or type(length) is not int or not 2 <= length <= config.context
            or type(batch_size) is not int or not 1 <= batch_size <= 64
            or not math.isfinite(lr) or not 0 < lr <= 0.1):
        raise ValueError("Invalid training hyperparameters")
    if len(train_tokens) <= length or len(validation_tokens) <= length:
        raise ValueError("Both corpora must be longer than the sequence length")
    if torch.equal(train_tokens, validation_tokens):
        raise ValueError("Training and validation corpora must differ")
    torch.manual_seed(seed)
    model = PhoenixTransformer(config).to(device)
    model.train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    generator = torch.Generator().manual_seed(seed)
    initial_val = evaluate(model, validation_tokens, length, batch_size, device)
    train_loss = None
    for _ in range(steps):
        x, y = batch(train_tokens, length, batch_size, generator, device)
        optimizer.zero_grad(set_to_none=True)
        _, loss = model(x, y)
        if not bool(torch.isfinite(loss)):
            raise RuntimeError("Training loss is not finite")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        train_loss = float(loss.item())
    final_val = evaluate(model, validation_tokens, length, batch_size, device)
    if not math.isfinite(final_val):
        raise RuntimeError("Validation loss is not finite")
    metrics = {
        "steps": steps, "seed": seed, "sequence_length": length, "batch_size": batch_size,
        "learning_rate": lr, "training_tokens": len(train_tokens),
        "validation_tokens": len(validation_tokens), "last_training_loss": train_loss,
        "initial_validation_loss": initial_val, "final_validation_loss": final_val,
        "validation_perplexity": math.exp(min(final_val, 80)),
        "parameters": sum(p.numel() for p in model.parameters()),
    }
    return model.eval(), metrics


def save_run(output: Path, model: PhoenixTransformer, metrics: dict, *, tokenizer=None):
    """Create a new run directory, never overwrite a prior run or use pickle."""
    tokenizer = tokenizer or ByteTokenizer()
    if tokenizer.VOCAB_SIZE != model.config.vocab_size:
        raise ValueError("Tokenizer vocabulary does not match model")
    output.mkdir(parents=False, exist_ok=False)
    weights = output / "model.safetensors"
    # save_model handles the tied embedding / output-head parameter.
    save_model(model.cpu(), str(weights))
    digest = hashlib.sha256()
    with weights.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    metadata = {
        "format": "phoenix-scratch-v1", "status": "experimental_unapproved",
        "tokenizer": "utf8-byte-v1", "config": asdict(model.config),
        "weights_sha256": digest.hexdigest(), "metrics": metrics,
    }
    if isinstance(tokenizer, ByteBPETokenizer):
        tokenizer_bytes = (json.dumps(tokenizer.to_dict(), sort_keys=True) + "\n").encode("utf-8")
        (output / "tokenizer.json").write_bytes(tokenizer_bytes)
        metadata["tokenizer"] = tokenizer.FORMAT
        metadata["tokenizer_sha256"] = hashlib.sha256(tokenizer_bytes).hexdigest()
    (output / "run.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-text", type=Path, required=True)
    parser.add_argument("--val-text", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["smoke", "tiny", "research"], default="smoke")
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--length", type=int, default=64)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--bpe-vocab-size", type=int,
                        help="Fit scratch BPE on training text only (258–770 target vocabulary)")
    parser.add_argument("--confirm-authorized-data", action="store_true")
    args = parser.parse_args()
    if not args.confirm_authorized_data:
        parser.error("Explicit permission for both local corpora is required")
    if args.train_text.samefile(args.val_text):
        parser.error("Use separate training and validation files")
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Select a new output directory under an existing parent")
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA is unavailable; no automatic device fallback")
    if args.device == "cpu":
        torch.set_num_threads(2)
    config = {"smoke": ModelConfig.smoke, "tiny": ModelConfig,
              "research": ModelConfig.research}[args.profile]()
    train_text = read_text(args.train_text)
    tokenizer = ByteTokenizer()
    if args.bpe_vocab_size is not None:
        tokenizer = ByteBPETokenizer.train(train_text, target_vocab_size=args.bpe_vocab_size)
        config = replace(config, vocab_size=tokenizer.VOCAB_SIZE)
    train_tokens = torch.tensor(tokenizer.encode(train_text), dtype=torch.long)
    # Validation is read only after the fit and is never used to learn merges.
    val_tokens = read_corpus(args.val_text, tokenizer)
    model, metrics = pretrain(config, train_tokens, val_tokens, steps=args.steps,
                              length=args.length, batch_size=args.batch_size,
                              lr=args.lr, seed=args.seed, device=args.device)
    save_run(args.output, model, metrics, tokenizer=tokenizer)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
