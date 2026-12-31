"""Synthetic CPU generation comparison; no corpus, real prompts or weights."""
import json
from statistics import median
from time import perf_counter

import torch
from .model import ModelConfig, PhoenixTransformer


def main():
    torch.set_num_threads(2)
    torch.manual_seed(41)
    config = ModelConfig()
    model = PhoenixTransformer(config).eval()
    prompt = torch.randint(0, config.vocab_size, (1, 128))
    kwargs = dict(max_new_tokens=32, eos_id=None)
    times = {False: [], True: []}
    # Warm up both paths and alternate order. No timing pass/fail threshold.
    for enabled in (False, True):
        model.generate(prompt, use_cache=enabled, **kwargs)
    outputs = {}
    for i in range(3):
        for enabled in ((False, True) if i % 2 == 0 else (True, False)):
            start = perf_counter()
            outputs[enabled] = model.generate(prompt, use_cache=enabled, **kwargs)
            times[enabled].append(perf_counter() - start)
    baseline, cached = median(times[False]), median(times[True])
    print(json.dumps({
        "synthetic_only": True, "device": "cpu", "threads": 2,
        "prompt_tokens": 128, "generated_tokens": 32, "repeats": 3,
        "parameters": sum(p.numel() for p in model.parameters()),
        "uncached_median_seconds": baseline, "cached_median_seconds": cached,
        "uncached_over_cached": baseline / cached,
        "generated_ids_match": bool(torch.equal(outputs[False], outputs[True])),
    }, indent=2))


if __name__ == "__main__":
    main()
