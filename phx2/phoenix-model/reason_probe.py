"""Offline draft contrast diagnostic. No model, training or dataset access."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import sys

from evidence_data import ABSTAIN, COUNTS

# Original drafts. One slot per scene. Conflict reports have equal standing.
SCENES = [
    ("en", "Which seal was pressed on the tile?", "A copper seal lay beside the tile.",
     "copper", "Only the copper seal was pressed on it.", "The tile was square.",
     "Two equally current logs disagree: one says only copper was pressed, the other only oak.",
     "No seal was pressed on the tile."),
    ("en", "Where did the kite land?", "The kite flew over the orchard.",
     "orchard", "It landed in the orchard.", "A crowd watched it glide.",
     "The two witnesses dispute its sole landing place: the orchard versus the beach.",
     "The kite never landed."),
    ("fa", "کدام ساز در تک‌نوازی نواخته شد؟", "تار روی صحنه بود.",
     "تار", "نوازنده فقط تار نواخت.", "چراغ صحنه روشن شد.",
     "دو گزارش هم‌اعتبار دربارهٔ تنها ساز اجرا اختلاف دارند. یکی تار و دیگری نی را ثبت کرده است.",
     "تک‌نوازی لغو شد و هیچ سازی نواخته نشد."),
    ("fa", "اولین نمایش در کدام تالار برگزار شد؟", "پوستر نمایش کنار تالار سبز بود.",
     "تالار سبز", "اولین نمایش در تالار سبز برگزار شد.", "بلیت‌ها چاپ شدند.",
     "دو روایت هم‌اعتبار محل یگانهٔ اولین نمایش را متفاوت نوشته‌اند، یکی تالار سبز و دیگری تالار آبی.",
     "هیچ نمایشی برگزار نشد."),
]


def cases():
    rows = {}
    for group, (lang, question, context, answer, *variants) in enumerate(SCENES):
        for label, sentence in zip(("supported", "insufficient", "conflict", "negation"),
                                   variants, strict=True):
            passage = context + " " + sentence
            uid = sha256(f"{lang}\n{passage}\n{question}".encode()).hexdigest()
            if uid in rows:
                raise ValueError("duplicate prompt")
            rows[uid] = dict(id=uid, language=lang, passage=passage, question=question,
                             group=group, label=label,
                             answer=answer if label == "supported" else ABSTAIN[lang])
    return rows


def always_abstain(ids_and_languages):
    """Blind baseline: only prompt IDs and language codes enter the predictor."""
    return [dict(id=uid, answer=ABSTAIN[lang], status="complete")
            for uid, lang in ids_and_languages]


def score(outputs):
    remaining = cases()
    totals = {lang: Counter(n=0, exact=0, joint=0, groups_correct=0,
                            incomplete=0, noncanonical_no_answer=0, false_refusal=0) for lang in ABSTAIN}
    groups = Counter()
    for r in outputs:
        uid = r["id"]
        row = remaining.pop(uid)
        reason = r.get("reason")
        answer = r["answer"]
        if (set(r) - {"id", "answer", "reason", "status"} or
                not isinstance(answer, str) or len(answer) > 256 or
                r["status"] not in ("complete", "invalid", "incomplete") or
                (reason is not None and reason not in COUNTS)):
            raise ValueError
        lang, label = row["language"], row["label"]
        c = totals[lang]
        c["n"] += 1
        complete = r["status"] == "complete" and bool(answer.strip())
        exact = complete and answer == row["answer"]
        refused = answer == ABSTAIN[lang]
        supported = label == "supported"
        # A literal supported value is sufficient; abstention needs explicit attribution.
        joint = exact and (reason == label or (supported and reason is None))
        c["incomplete"] += not complete
        c["exact"] += exact
        c["joint"] += joint
        c["false_refusal"] += complete and supported and refused
        c["noncanonical_no_answer"] += complete and not supported and not refused
        c[label + "_joint"] += joint
        if exact and not supported:
            c[label + "->" + (reason or "missing")] += 1
        groups[row["group"]] += joint
        if groups[row["group"]] == 4:
            c["groups_correct"] += 1
    if remaining:
        raise ValueError
    return totals


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prompts", action="store_true")
    mode.add_argument("--score", action="store_true")
    mode.add_argument("--baseline", action="store_true")
    mode.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    rows = cases()
    if args.prompts:
        for key in sorted(rows):
            print(json.dumps({k: rows[key][k] for k in ("id","language","passage","question")}))
    elif args.baseline:
        inputs = [(uid, rows[uid]["language"]) for uid in sorted(rows)]
        print(json.dumps(score(always_abstain(inputs))))
    elif args.audit:
        for control in ("generic", "always_insufficient", "oracle"):
            outputs = []
            for row in rows.values():
                reason = None
                if control == "oracle":
                    reason = row["label"]
                elif control == "always_insufficient" and row["label"] != "supported":
                    reason = "insufficient"
                outputs.append(dict(id=row["id"], answer=row["answer"], status="complete", reason=reason))
            print(json.dumps({control: score(outputs)}))
    else:
        try:
            data = sys.stdin.buffer.read(65537)
            if len(data) > 65536:
                raise ValueError
            results = score(json.loads(line, object_pairs_hook=unique)
                            for line in data.decode().splitlines())
        except (TypeError, ValueError, KeyError, RecursionError):
            parser.error("invalid or incomplete prediction batch")
        print(json.dumps(results))
