"""Bounded, single-turn local Phoenix Mini preview; not an approved assistant.

No network, tools, code execution, persistent conversation or prompt logging.
Only trusted locally generated Mini checkpoints are accepted.
"""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys
import unicodedata

import torch

from . import ModelConfig
from .evaluate import restore
from .mini import VERSION, prompt

MAX_INPUT_BYTES = 4096
MAX_REPLY_TOKENS = 64


def load_mini(run):
    # Check bounds before restoring tensors, and reject larger research profiles.
    for name, limit in (("run.json", 65536), ("model.safetensors", 8 * 1024 * 1024)):
        if not (run / name).is_file() or (run / name).stat().st_size > limit:
            raise ValueError("Missing or oversized local Mini artifact")
    vocab_file = run / "tokenizer.json"
    if vocab_file.exists() and vocab_file.stat().st_size > 1024 * 1024:
        raise ValueError("Oversized tokenizer")
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    cfg = ModelConfig(**meta["config"])
    profile = meta.get("metrics", {}).get("spec", {}).get("profile", "mini")
    expected = {"mini": ModelConfig.mini(), "wide": ModelConfig.mini_wide()}.get(profile)
    if (expected is None or asdict(cfg) != asdict(replace(expected, vocab_size=cfg.vocab_size))
            or meta.get("metrics", {}).get("spec", {}).get("version") != VERSION):
        raise ValueError("Expected an instruction-trained Mini checkpoint")
    return restore(run)


def has_control(text):
    return any(unicodedata.category(char) in ("Cc", "Cs") and char not in "\n\t"
               for char in text)


@torch.inference_mode()
def answer(model, tokenizer, question, language, max_new_tokens=MAX_REPLY_TOKENS):
    if (language not in ("fa", "en", "code") or not isinstance(question, str)
            or not question.strip() or has_control(question)
            or len(question.encode("utf-8")) > MAX_INPUT_BYTES
            or type(max_new_tokens) is not int or not 1 <= max_new_tokens <= MAX_REPLY_TOKENS):
        raise ValueError("Invalid or oversized question or generation budget")
    prefix = [tokenizer.BOS] + tokenizer.encode(
        prompt({"language": language, "turns": [question, ""]}), boundaries=False)
    budget = min(max_new_tokens, model.config.context - len(prefix) + 1)
    if budget < 1:
        raise ValueError("Question exceeds model context")
    ids = model.generate(torch.tensor([prefix], dtype=torch.long),
                         max_new_tokens=budget, eos_id=tokenizer.EOS,
                         preallocate=True)[0, len(prefix):].tolist()
    text = tokenizer.decode(ids)
    if (not ids or tokenizer.BOS in ids or "\ufffd" in text or has_control(text)
            or not text.strip()):
        status = "invalid"
    elif ids[-1] != tokenizer.EOS:
        status = "incomplete"
    else:
        status = "complete"
    return {"experimental": True, "status": status, "answer": text if status == "complete" else None,
            "generated_tokens": len(ids), "budget": budget}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--language", choices=("fa", "en", "code"), required=True)
    parser.add_argument("--max-new-tokens", type=int, default=MAX_REPLY_TOKENS)
    parser.add_argument("--confirm-experimental", action="store_true", required=True,
                        help="Use a trusted local checkpoint; answers may be incorrect")
    args = parser.parse_args()
    torch.set_num_threads(2)
    try:
        # A pipe or redirected stdin avoids putting the prompt on the command line.
        question = sys.stdin.read(MAX_INPUT_BYTES + 1).rstrip("\n")
        model, tokenizer = load_mini(args.run)
        result = answer(model, tokenizer, question, args.language, args.max_new_tokens)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        # Do not echo prompt content, paths or model internals in error output.
        parser.exit(2, "Mini preview: invalid checkpoint, input, or generation settings.\n")
    # JSON escapes all control and non-ASCII characters, including terminal escapes.
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
