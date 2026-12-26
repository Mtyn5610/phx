"""Pack a trusted Mini checkpoint into a little-endian weight-only int8 file."""
import argparse
from dataclasses import replace
from pathlib import Path
import struct
import torch

from . import ModelConfig
from .evaluate import restore


def weights(model):
    yield model.embedding.weight
    for b in model.blocks:
        yield from [b.attn_norm.weight, b.attn.q.weight, b.attn.k.weight,
                    b.attn.v.weight, b.attn.out.weight, b.mlp_norm.weight,
                    b.gate.weight, b.up.weight, b.down.weight]
    yield model.norm.weight


@torch.no_grad()
def pack(model, output, *, reference=False):
    cfg = model.config
    wide = cfg == replace(ModelConfig.mini_wide(), vocab_size=cfg.vocab_size)
    if not wide and cfg != replace(ModelConfig.mini(), vocab_size=cfg.vocab_size):
        raise ValueError("Expected the Mini architecture")
    blob = bytearray(struct.pack("<4sI", b"PHW1" if wide else b"PHM1", cfg.vocab_size))
    for param in weights(model):
        x = param.detach().cpu().float()
        if not torch.isfinite(x).all():
            raise ValueError("Invalid weight")
        if x.ndim == 1:
            blob.extend(x.numpy().astype("<f4").tobytes())
        else:
            scale = x.abs().amax(dim=1, keepdim=True).clamp_min(1e-8) / 127
            q = (x / scale).round().clamp(-127, 127).to(torch.int8)
            blob.extend(scale.numpy().astype("<f4").tobytes())
            blob.extend(q.numpy().tobytes())
            if reference:
                param.copy_(q.float() * scale)
    with output.open("xb") as target:
        target.write(blob)
    return len(blob)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    model, _ = restore(args.run)
    print(pack(model, args.output))
