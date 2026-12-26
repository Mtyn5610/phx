"""Generate held-out responses without executing generated code."""
import argparse
import json
from pathlib import Path
import statistics
import time
import unicodedata

import torch

from .evaluate import restore, digest
from .mini import read_rows, prompt, read_text


def normalized(text):
    return unicodedata.normalize("NFC", text.strip()).translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


def familiar():
    """Unseen inputs to practiced tasks, never pooled with the held-out families."""
    rows = []
    for i, word in enumerate(("train", "tiger", "farm", "forest", "plane", "salt",
                              "water", "mirror", "cup", "school", "rat", "bridge")):
        n = i + 25
        digits = str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        for lang, question, answer in [
            ("fa", f"عدد {digits} زوج است یا فرد؟", "فرد" if n % 2 else "زوج"),
            ("en", f"Write {word} in uppercase.", word.upper()),
            ("code", f"Output of print(len(range({n})))?", str(n)),
        ]:
            rows.append(dict(language=lang, family="familiar", turns=[question, answer]))
    return rows


@torch.inference_mode()
def assess(run, data, *, show=False):
    meta = json.loads(read_text(run/"run.json"))
    if meta["metrics"]["spec"]["dataset"] != digest(data/"manifest.json"):
        raise ValueError("Wrong evaluation dataset")
    model, tok = restore(run)
    totals = {}
    # Diagnostic only: a fixed subset of the training set for the same three tasks.
    train = read_rows(data, "train")
    recall = [row for family in ("parity", "caps", "range")
              for row in [r for r in train if r["family"] == family][:12]]
    sections = {lang: read_rows(data, "heldout-" + lang) for lang in ("fa", "en", "code")}
    sections.update(familiar=familiar(), train_recall=recall)
    for lang, rows in sections.items():
        exact = complete = manual = 0
        for row in rows:
            prefix = [tok.BOS] + tok.encode(prompt(row), boundaries=False)
            limit = min(64, model.config.context - len(prefix))
            if limit < 1:
                raise ValueError("Prompt exceeds model context")
            result = model.generate(torch.tensor([prefix]), max_new_tokens=limit,
                                    eos_id=tok.EOS, preallocate=True)
            ids = result[0, len(prefix):].tolist()
            answer = tok.decode(ids)
            expected = row["turns"][-1]
            valid = ids[-1] == tok.EOS and tok.BOS not in ids and "\ufffd" not in answer
            correct = valid and normalized(answer) == normalized(expected)
            exact += int(correct)
            complete += int(valid)
            manual += int(correct and row["family"].startswith("manual-"))
            if show:
                print(json.dumps(dict(section=lang, question=prompt(row), answer=answer, expected=expected,
                                      correct=correct), ensure_ascii=True))
        totals[lang] = dict(exact=exact, total=len(rows), complete=complete, manual_exact=manual)
    return totals


@torch.inference_mode()
def benchmark(run):
    model, tok = restore(run)
    cfg = model.config
    inputs = torch.tensor([[tok.BOS] + [42]*63])
    report = {}
    reference = None
    original = torch.get_num_threads()
    try:
        for threads, budget in [(1, 16), (2, 32)]:
            torch.set_num_threads(threads)
            for static in (False, True):
                times = []
                for _ in range(6):
                    start = time.perf_counter()
                    out = model.generate(inputs, max_new_tokens=budget, eos_id=None,
                                         preallocate=static)
                    times.append(time.perf_counter() - start)
                if static and not torch.equal(reference, out):
                    raise AssertionError("Cache changed generated IDs")
                reference = out
                size = 2 * cfg.layers * cfg.kv_heads * (cfg.width // cfg.heads)
                report[f"{threads}t_{budget}tokens_{'fixed' if static else 'dynamic'}"] = {
                    "median_ms": round(statistics.median(times[1:]) * 1000, 3),
                    "kv_bytes_at_end": size * (inputs.shape[1]+budget-1) * model.embedding.weight.element_size(),
                }
    finally:
        torch.set_num_threads(original)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--threads", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    print(json.dumps(assess(args.run, args.data, show=args.show)))
    print(json.dumps(benchmark(args.run)))
