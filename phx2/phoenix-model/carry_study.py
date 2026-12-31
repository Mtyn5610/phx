"""Research only. Generated addition tasks, no file or calculator at decode."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import resource
import tempfile
import time

FORMS = {
    "train": (("Add {} and {}.", "What is {} plus {}?"),
              ("{} و {} را جمع کن.", "حاصل {} به اضافه {} چیست؟")),
    "val": (("Total {} and {}.",), ("جمع {} و {} چقدر است؟",)),
    "test": (("Find the sum of {} and {}.", "How much is {} added to {}?"),
             ("مجموع {} و {} چند است؟", "اگر به {} عدد {} را بیفزاییم چند می‌شود؟")),
}


def trace(a, b):
    carry = 0
    columns = []
    for x, y in zip(str(a)[::-1], str(b)[::-1], strict=True):
        carry, digit = divmod(int(x)+int(y)+carry, 10)
        columns.append(f"{digit}{carry}")
    return ",".join(columns) + "=" + str(a+b)


def parse(text, traced):
    prefix = r"[0-9][01](?:,[0-9][01]){1,3}=" if traced else ""
    match = re.fullmatch(prefix + r"([1-9][0-9]{1,4})", text or "")
    return match[1] if match else None


def groups():
    rng = random.Random(731)
    out = {key: [] for key in FORMS}
    for width in (2, 3, 4):
        pool = list(range(10**(width-1), 10**width))
        rng.shuffle(pool)
        for split, values in (("train",pool[36:]), ("val",pool[:18]), ("test",pool[18:36])):
            if width == 4 and split != "test":
                continue
            buckets = [[], []]
            for i, a in enumerate(values[:64]):
                for b in values[:i]:
                    carries = any(p[1]=="1" for p in trace(a,b).split("=")[0].split(","))
                    buckets[carries].append((a,b))
            quota = dict(train=64, val=4, test=8)[split]
            for carry, bucket in enumerate(buckets):
                for i, (a,b) in enumerate(rng.sample(bucket,quota)):
                    if rng.randrange(2):
                        a,b = b,a
                    out[split].append((a,b,width,carry,i))
    return out


def questions(split, rows):
    for a,b,width,carry,i in rows:
        for lang, forms in zip(("en","fa"), FORMS[split]):
            q = forms[i % len(forms)].format(a,b)
            if lang == "fa":
                q = q.translate(str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹"))
            yield lang,q,a,b,width,carry


def prepare(path, data, traced):
    manifest = dict(files={}, families={})
    for split in ("train", "val"):
        rows = [dict(language=l, turns=[q, trace(a,b) if traced else str(a+b)], family=split)
                for l,q,a,b,_,_ in questions(split,data[split])]
        raw = "".join(json.dumps(r)+"\n" for r in rows).encode()
        (path/f"{split}.jsonl").write_bytes(raw)
        manifest["files"][split] = dict(sha256=sha256(raw).hexdigest(), examples=len(rows))
        manifest["families"][split] = split
    (path/"manifest.json").write_text(json.dumps(manifest))


def main():
    import torch
    from phoenix_model.mini import fit, read_rows, encode
    from phoenix_model.mini_chat import answer, load_mini
    torch.set_num_threads(2)
    start, cpu = time.perf_counter(), time.process_time()
    data = groups()
    print(sha256(json.dumps(data).encode()).hexdigest())
    for seed in (37,83):
        for traced in (False,True):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)
                prepare(path,data,traced)
                opts = dict(seed=seed, shuffle=True, digit_policy="digits-v1")
                fit(path,path/"half",160,**opts)
                metrics = fit(path,path/"end",160,resume=path/"half",**opts)
                model,tok = load_mini(path/"end")
                counts = Counter()
                for lang,q,a,b,width,carry in questions("test", data["test"]):
                    reply = answer(model,tok,q,lang,max_new_tokens=20)
                    value = parse(reply["answer"],traced)
                    exact = value == str(a+b)
                    counts.update(dict(n=1, complete=int(reply["status"]=="complete"),
                                       formatted=int(value is not None), exact=int(exact)))
                    print(json.dumps([seed,traced,lang,width,carry,q,str(a+b),reply["answer"],exact]))
                targets = [int((encode(r,tok,384)[1]!=-100).sum()) for r in read_rows(path,"train")]
                print(seed,traced,metrics["steps"],metrics["parameters"],sum(targets),dict(counts),flush=True)
    print(time.perf_counter()-start,time.process_time()-cpu,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main()
