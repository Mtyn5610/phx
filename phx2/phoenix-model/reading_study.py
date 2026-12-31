"""Frozen short-reading development only. No final scoring path."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from duration import DIGITS, total
from phoenix_model.answers import normalized

ROOT = Path(__file__).resolve().parent/"reading"
DEV = "3d05eb204bc6578eeeef4456fd224a235a1b680b74156e96fd6d7c26d92ead95"
UNKNOWN = {"fa": ["نامشخص","معلوم نیست","در متن نیامده","ذکر نشده"],
           "en": ["unknown","not stated","not specified","cannot tell"]}


def development():
    raw = (ROOT/"dev.txt").read_bytes()
    if sha256(raw).hexdigest() != DEV:
        raise ValueError("Changed development set")
    for row in raw.decode().splitlines():
        yield row.split("|")


def canonical(text):
    return " ".join(normalized(text).translate(DIGITS).casefold().split()).rstrip(".!?؟")


def grade(lang, key, reply):
    keys = UNKNOWN[lang] if key == "?" else key.split(";")
    valid = reply["status"] == "complete"
    text = reply["answer"] if valid else ""
    refusal = canonical(text) in UNKNOWN[lang]
    return Counter(n=1, exact=normalized(text)==normalized(keys[0]),
                   semantic=canonical(text) in map(canonical, keys), complete=valid,
                   unknown=key=="?", abstain=refusal and key=="?",
                   false_refusal=refusal and key!="?", invalid=reply["status"]=="invalid")


def question(lang, story, query):
    instruction = ("کوتاه پاسخ بده. اگر نگفته، بنویس نامشخص." if lang=="fa"
                   else "Answer briefly. If not stated, say unknown.")
    return f"{story}\n{query}\n{instruction}"


def rebuild(root, arm):
    from phoenix_model.mini import fit, read_rows, ByteBPETokenizer, prompt
    import prepare_mini
    import prepare_v4
    data, path = root/"data", root/"run"
    if arm == "v3":
        prepare_mini.prepare(data, 3)
        fit(data, path, 200)
    else:
        prepare_v4.prepare(data)
        lm = None
        if arm == "notes":
            import notebooks
            from lm_study import warm
            train = read_rows(data,"train")
            tok = ByteBPETokenizer.train("\n".join(prompt(r)+r["turns"][1] for r in train))
            lm = root/"lm"
            warm(notebooks.audit(tok,read_rows(data,"dev")), tok, 42, lm)
        fit(data, path, 534, shuffle=True, profile="wide" if arm=="wide" else "mini", lm_run=lm)
    return path


def trial(root, arm):
    import torch
    from phoenix_model.mini_chat import load_mini, answer
    torch.set_num_threads(2)
    start, cpu = perf_counter(), process_time()
    path = rebuild(root, arm)
    built = perf_counter()
    model, tok = load_mini(path)
    scores, times = defaultdict(Counter), defaultdict(list)
    checked = set()
    for lang, skill, _, query, a, ka, b, kb in development():
        pair = []
        for story, key in ((a,ka),(b,kb)):
            q = question(lang, story, query)
            if lang not in checked:
                cmd = [sys.executable,"-m","phoenix_model.mini_chat","--run",str(path),
                       "--language",lang,"--confirm-experimental"]
                cli = json.loads(subprocess.check_output(cmd,input=q.encode(),timeout=20))
                if cli != answer(model,tok,q,lang):
                    raise ValueError("CLI mismatch")
                checked.add(lang)
            t = perf_counter()
            reply = answer(model,tok,q,lang)
            times[lang].append((perf_counter()-t)*1000)
            score = grade(lang,key,reply)
            pair.append(score["semantic"])
            for group in (lang,lang+"_"+skill):
                scores[group].update(score)
        scores[lang]["pairs"] += all(pair)
    p95 = {l:round(sorted(ts)[math.ceil(.95*len(ts))-1],2) for l,ts in times.items()}
    print(json.dumps(dict(arm=arm, rebuild=round(built-start,2), wall=round(perf_counter()-start,2),
                          cpu=round(process_time()-cpu,2), p95=p95, scores=scores,
                          kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


def duration_control():
    counts = Counter()
    for lang, skill, _, _, a, ka, b, kb in development():
        if skill == "math" and " + " in a:
            for story,key in ((a,ka),(b,kb)):
                # Oracle supplies the duration expression, not a prose parser.
                guess = total(story.split(": ",1)[1])
                counts[lang] += normalized(guess)==normalized(key.split(";")[0])
    return counts


if __name__ == "__main__":
    if len(sys.argv)==1:
        print("duration only", duration_control(),flush=True)
        for arm in ("v3","wide","notes"):
            with TemporaryDirectory() as tmp:
                subprocess.run([sys.executable,__file__,tmp,arm],check=True,timeout=300)
    else:
        trial(Path(sys.argv[1]),sys.argv[2])
