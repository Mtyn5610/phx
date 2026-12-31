"""Matched synthetic recall probes. No final benchmark access or selection."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import torch
from prepare_v4 import FRAMES, OPS, LESSONS, UNITS, FA_UNITS, FA
from phoenix_model.mini import encode, fit, prompt
from phoenix_model.mini_chat import answer, load_mini
from phoenix_model.pack import pack

GROUPS = dict(train=(0, 0, 0), val=(40, 4, 0), value=(16, 0, 0),
              frame=(0, 3, 0), concept=(0, 0, 2), joint=(16, 3, 2))


def rows(group):
    shift, frame, k = GROUPS[group]
    for lang in ("fa", "en"):
        fa = int(lang == "fa")
        for a in range(100+shift, 108+shift):
            b = a+27
            source, dest = (FA_UNITS if fa else UNITS)[k][:2]
            lesson = LESSONS[k]
            task = "با یک تساوی ضرب نشان بده" if fa else "Show one multiplication equation"
            for domain, question, expected in (
                ("units", f"{a} {source} = ? {dest}", str(a*UNITS[k][2])),
                ("math", f"{OPS[k][fa]}: {b}, {a}", str(OPS[k][2](b, a))),
                ("lesson", f"{lesson[fa]} = {a}. {lesson[2+fa]}? {task}",
                 f"{a} × {lesson[-1]} = {a*lesson[-1]}"),
            ):
                turns = [FRAMES[frame][fa].format(question), expected]
                yield dict(family=domain+"-"+group, language=lang,
                           turns=[t.translate(FA) if fa else t for t in turns])


def prepare(data):
    data.mkdir()
    manifest = dict(source="phoenix-recall-v1", files={}, families={})
    for group in ("train", "val"):
        records = list(rows(group))
        raw = "".join(json.dumps(r)+"\n" for r in records).encode()
        (data/f"{group}.jsonl").write_bytes(raw)
        manifest["files"][group] = dict(examples=len(records), sha256=hashlib.sha256(raw).hexdigest())
        manifest["families"].update({r["family"]: group for r in records})
    (data/"manifest.json").write_text(json.dumps(manifest))


def audit(row, tok, context):
    q, text = row["turns"]
    prefix = [tok.BOS]+tok.encode(prompt(dict(language=row["language"], turns=[q, ""])), boundaries=False)
    target = tok.encode(text, boundaries=False)+[tok.EOS]
    x, y = encode(row, tok, context)
    if (tok.decode(prefix) != prompt(row) or tok.decode(target) != text or
            x.tolist() != prefix+target[:-1] or y.tolist() != [-100]*(len(prefix)-1)+target
            or len(prefix)+64 > context):
        raise ValueError("Encoding, alignment or budget failure")
    return x, target


@torch.inference_mode()
def score(path, quantized=False):
    model, tok = load_mini(path)
    if quantized:
        pack(model, path/"int8.phm", reference=True)
    for group in GROUPS:
        if group == "val":
            continue
        stats = Counter()
        for row in rows(group):
            q, text = row["turns"]
            x, target = audit(row, tok, model.config.context)
            pred = model(x[None])[0][0, -len(target):].argmax(-1).tolist()
            hits = [p == t for p,t in zip(pred,target)]
            reply = answer(model, tok, q, row["language"], 16)
            long_reply = answer(model, tok, q, row["language"], 64) if len(target)>16 else reply
            exact = reply["answer"] == text
            stats.update(n=1, over16=len(target)>16, recovered=not exact and long_reply["answer"]==text, hits=sum(hits), tokens=len(target), first=hits[0], eos=hits[-1],
                         forced=all(hits), exact=exact, complete=reply["status"]=="complete",
                         capped=reply["status"]=="incomplete", invalid=reply["status"]=="invalid",
                         mismatch=all(hits)!=exact)
            stats["max_x"] = max(stats["max_x"], len(x))
            if exact:
                stats[row["language"]] += 1
                stats[row["family"].split("-")[0]] += 1
        print(path.name, "int8" if quantized else "fp32", group, json.dumps(stats), flush=True)


def cli(path):
    model, tok = load_mini(path)
    client = Path(__file__).resolve().parents[1]/"phoenix-client"/"main_client.py"
    for row in list(rows("train"))[::24]:
        lang, q = row["language"], row["turns"][0]
        cmd = [sys.executable, str(client), "mini", "ask", "--language", lang,
               "--run", str(path), "--confirm-experimental"]
        p = subprocess.run(cmd, input=q.encode(), capture_output=True, timeout=20)
        reply = answer(model, tok, q, lang, 16)
        if (p.returncode != (0 if reply["answer"] else 2)
                or json.loads(p.stdout)["answer"] != reply["answer"]):
            raise RuntimeError("Client mismatch")
        print(lang, q, p.stdout.decode().strip())


if __name__ == "__main__":
    start = perf_counter()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        prepare(root/"data")
        for seed in (42, 173):
            path = root/str(seed)
            print(fit(root/"data", path, 320, every=80, seed=seed, shuffle=True))
            score(root/f"{seed}-step-80")
            score(path)
            score(path, True)
            cli(path)
    print("seconds", perf_counter()-start, "peak KiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
