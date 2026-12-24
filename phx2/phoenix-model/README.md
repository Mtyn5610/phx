# Phoenix scratch model research

This module implements a decoder-only language model from random weights.
PyTorch provides tensor kernels/autograd, not pretrained weights. Architecture:
causal grouped-query attention, rotary positions, RMSNorm, SwiGLU, tied token
embeddings, gradient clipping and AdamW. The UTF-8 byte tokenizer round-trips
Persian, English, code and other Unicode but is not yet a production tokenizer.

| Profile | Width | Layers | Heads / KV | Context (bytes/tokens) | Purpose |
|---|---:|---:|---:|---:|---|
| smoke | 64 | 2 | 4 / 2 | 64 | CPU correctness and tiny synthetic fit |
| tiny | 256 | 6 | 8 / 2 | 1024 | development experiments |
| research | 768 | 18 | 12 / 4 | 4096 | scaling research, requires capacity planning |

None of these profiles is a trained professional assistant. Parameter counts are
architecture choices; benchmark model quality and resource usage before scaling.
The current implementation uses portable repeated K/V heads and full-sequence
greedy inference (no KV cache, distributed training, packing or quantization).
Those optimizations, a learned Persian/code-friendly tokenizer, instruction data,
safety eval, and separate voice/vision models are future work.

## Run tests

In a Python 3.12 virtual environment, install `requirements.txt`; for CPU-only
development use the pinned CPU-wheel command in the CI workflow.

```sh
python -m unittest discover -s tests -v
```

The test constructs synthetic strings in code, trains briefly, measures
validation loss, checks causality, and round-trips a checkpoint. It does not
evaluate reasoning, factuality, Persian ability, coding or safety.

## Run an authorized local experiment

Use **separate, legally usable** UTF-8 training and validation documents, with
no user conversations, vault data, passwords or credentials. Verify data
provenance and remove near-duplicates across splits outside this script. The
development loader caps each file at 16 MiB and never fetches a corpus.

```sh
mkdir -p runs
python -m phoenix_model.train --profile smoke --device cpu \
  --train-text /path/to/authorized-train.txt \
  --val-text /path/to/authorized-val.txt --output runs/experiment-001 \
  --steps 30 --length 32 --confirm-authorized-data
```

The script saves `model.safetensors` (not pickle) and `run.json` with run
settings, loss, parameter count and SHA-256. It refuses to overwrite an existing
run. No dataset, model weights, secrets or checkpoints belong in Git. Saved
weights are marked experimental/unapproved; no app or production endpoint
loads them automatically. The CPU runner does not publish test weights.
Validation here checks next-token loss only, not a release readiness score.
The old local-model adapter remains an optional, independent development path.
