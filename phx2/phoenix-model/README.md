# Phoenix scratch model research
[بازبینی مستقل در دسته‌های چهارتایی](EVIDENCE_DATA_FA.md)

[راهنمای Phoenix Mini، ذخیره و ادامه آموزش، ارزیابی و خروجی ۸ بیتی](MINI_FA.md)

This module implements a decoder-only language model from random weights.
PyTorch provides tensor kernels/autograd, not pretrained weights. Architecture:
causal grouped-query attention, rotary positions, RMSNorm, SwiGLU, tied token
embeddings, gradient clipping and AdamW. The UTF-8 byte baseline and optional scratch-trained byte BPE preserve
Persian, English, code and other Unicode without normalization. Neither is
claimed to be a production tokenizer.

| Profile | Width | Layers | Heads / KV | Context (bytes/tokens) | Purpose |
|---|---:|---:|---:|---:|---|
| smoke | 64 | 2 | 4 / 2 | 64 | CPU correctness and tiny synthetic fit |
| mini | 128 | 4 | 4 / 2 | 384 | CPU instruction experiment via phoenix_model.mini |
| tiny | 256 | 6 | 8 / 2 | 1024 | development experiments |
| research | 768 | 18 | 12 / 4 | 4096 | scaling research, requires capacity planning |

None of these profiles is a trained professional assistant. Parameter counts are
architecture choices; benchmark model quality and resource usage before scaling.
Greedy inference now uses a request-local compact grouped KV cache: prompt
prefill once, then only one token per step with the correct RoPE offset. The
uncached reference path remains available as `use_cache=False`. Attention still
expands K/V temporarily for the portable kernel; cache growth uses tensor
concatenation by default, with optional per-request preallocation. Mini adds
synthetic instruction fixtures and weight-only int8 export. Distributed training,
sequence packing, a larger representative multilingual tokenizer, representative instruction data,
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

## Measure decode optimization

```sh
python -m phoenix_model.benchmark
```

This compares median cached vs uncached generation over identical synthetic
input with randomly initialized weights on CPU. The model tests verify prefix
logits, generated token IDs, compact cache shape and separation between calls.
Speed is hardware-dependent, so the benchmark has no fixed timing threshold.
This is not a quality evaluation or a mobile latency guarantee.

## Fit an original tokenizer (optional)

Add `--bpe-vocab-size 512` to the authorized training command above. The
research trainer learns deterministic BPE merges from the first 128 KiB of
the **training** text only (no validation leakage through vocabulary fitting),
preserves exact whitespace and Unicode, and falls back to bytes for unseen
text. The target vocabulary is 258–770; the actual size may be smaller when
no repeated pairs remain. It is intentionally bounded, not a scale-out
tokenizer trainer. Save the resulting `tokenizer.json` alongside weights;
its SHA-256 is included in `run.json`. Treat tokenizer files as training
artifacts and keep them local; they can encode substrings of the corpus.
A tokenizer change requires a matching model vocabulary and a fresh run.
Compression measured on synthetic test strings is not Persian quality.

## Offline held-out evaluation

Use trusted local runs only. Manifest digests detect accidental file changes,
but do not authenticate the author. Supply three distinct authorized UTF-8
documents excluded from training, tokenizer fitting and validation.

```sh
python -m phoenix_model.evaluate --run runs/experiment-001 \
  --fa data/heldout-fa.txt --en data/heldout-en.txt --code data/heldout-code.txt \
  --confirm-authorized-data
```

The evaluator scores every content token once, conditioning on BOS and
available left context with half-context stride. EOS is excluded. It prints
aggregate metrics only. Compare bits per UTF-8 byte on identical documents
across tokenizers. Lower values indicate better predictive compression.
The code rejects identical test files. Operators still need to check overlap
with training and validation. These metrics do not measure instruction
following, program correctness or factual accuracy.


## آزمایش کوچک و رایگان روی CPU

مولد `prepare_seed.py` بدون دانلود یا دسترسی به داده کاربر، ۱۴۴ مثال ساختگی از ۱۲ قالب می‌سازد. ۷۲ مثال برای آموزش، ۳۶ برای اعتبارسنجی و ۱۲ مثال آزمون برای هر یک از فارسی، انگلیسی و پایتون کنار گذاشته می‌شود. تمام تغییرات عددی هر قالب در یک بخش می‌مانند. متن گفت‌وگوها برای پیش‌بینی توکن بعدی استفاده می‌شود. این آزمایش آموزش تخصصی پاسخ‌گویی یا سنجش درستی جواب‌ها نیست.

با وابستگی‌های نصب‌شده از پوشه مدل اجرا کنید.

```sh
mkdir -p data runs
python prepare_seed.py --output data/seed-v1
python -m phoenix_model.train --profile smoke --device cpu --steps 100 --length 64 \
  --bpe-vocab-size 384 --train-text data/seed-v1/train.txt --val-text data/seed-v1/val.txt \
  --output runs/seed-v1 --confirm-authorized-data
python -m phoenix_model.evaluate --run runs/seed-v1 --fa data/seed-v1/heldout-fa.txt \
  --en data/seed-v1/heldout-en.txt --code data/seed-v1/heldout-code.txt --confirm-authorized-data
```

خروجی باید در مسیر تازه باشد. فایل manifest.json تعداد، حجم، هش فایل‌ها و تقسیم قالب‌ها را ثبت می‌کند. آزمون خودکار همین تنظیمات را در پوشه موقت اجرا می‌کند و اعداد را با برچسب PHX_SEED_V1 در گزارش CI می‌نویسد. وزن‌های آزمایشی پس از تست حذف می‌شوند. هر بخش آزمون فقط یک قالب دارد و برای سنجش توانایی عمومی مدل کافی نیست.


## Local Mini text preview

Once you have trained a trusted local Mini instruction checkpoint using the
instructions in MINI_FA.md, run one bounded experimental request:

```sh
printf '%s\n' 'Write apple in uppercase.' | python -m phoenix_model.mini_chat \
  --run runs/mini-v3-200 --language en --confirm-experimental
````

This returns a JSON result, never executes generated text, and omits invalid or
incomplete answers. The complete flag is structural, not an accuracy or safety
judgment. No network or conversation storage. Do not use for important decisions
or supply private data. This entry point is not a generally capable assistant.

[تألیف و بازبینی آفلاین دادهٔ شاهد](EVIDENCE_DATA_FA.md)
