"""Blind prompt overlap check. Return counts only; never evaluate a model."""
from completion_dev import items
from notebooks import documents, key
import prepare_mini
from phoenix_model.mini import read_rows
from pathlib import Path
from tempfile import TemporaryDirectory
import prepare_v4


def grams(text):
    words = key(text).split()
    return {tuple(words[i:i+5]) for i in range(len(words)-4)}


def compare():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)/"v4"
        prepare_v4.prepare(root)
        groups = {"development": (q for _,_,q,_ in items()),
                  "v3_locked": (turns[0] for split,_,_,turns in prepare_mini.rows()
                                if split.startswith("heldout")),
                  "v3_val": (turns[0] for split,_,_,turns in (*prepare_mini.rows(), *prepare_mini.expanded_rows())
                             if split == "val")}
        for split in ("val", "dev"):
            groups["v4_"+split] = [r["turns"][0] for r in read_rows(root,split)]
        docs = [text for _,_,text in documents()]
        normalized = " " + " | ".join(key(d) for d in docs) + " "
        phrases = set().union(*(grams(d) for d in docs))
        for name, prompts in groups.items():
            total = full = partial = 0
            for q in prompts:
                total += 1
                full += (" "+key(q)+" ") in normalized
                partial += bool(grams(q) & phrases)
            print(name,total,full,partial)
            if full or partial:
                raise ValueError("Overlap detected")


if __name__ == "__main__":
    compare()
