"""Development only. Contrast evidence with the same choices but no query."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import permutations
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import torch
from notebooks import key
from phoenix_model.mini import prompt
from phoenix_model.mini_chat import load_mini
from reading_study import rebuild

ORDERS = tuple(permutations(range(3)))
LABELS = ("ABC","123")


def groups():
    raw = Path(__file__).with_name("reading").joinpath("evidence.txt").read_bytes()
    if sha256(raw).hexdigest() != "7504c2a60eb9bed636b42db85c72d71a5e75af356e903451db6ea15cd3d4791b":
        raise ValueError("Changed development data")
    for line in raw.decode().splitlines():
        lang, skill, a, b, q1, q2, q3 = line.split("|")
        yield lang, skill, (a,b,"اطلاعات کافی نیست" if lang=="fa" else "Not enough information"), (q1,q2,q3)


def lexical(options, query):
    words = set(key(query).split())
    a,b = [len(words & set(key(s).split())) for s in options[:2]]
    return 2 if a==b else int(b>a)


def winner(values):
    ids = values.argsort(descending=True)
    return int(ids[0]) if values[ids[0]]-values[ids[1]] > 1e-7 else -1


def labels(tok, alphabet):
    ids = [tok.encode(c, boundaries=False) for c in alphabet]
    if any(len(i)!=1 for i in ids) or len(set(i[0] for i in ids))!=3:
        raise ValueError("Incomparable labels")
    return [i[0] for i in ids]


@torch.inference_mode()
def scores(model, tok, lang, options, query):
    instruction = ("کدام گزینه پاسخ را مشخص می‌کند؟ فقط برچسب را بده." if lang=="fa"
                   else "Which option establishes the answer? Give only its label.")
    result = []
    for alphabet in LABELS:
        rows = []
        for order in ORDERS:
            choices = "\n".join(f"{c}) {options[i]}" for c,i in zip(alphabet,order))
            text = prompt(dict(language=lang, turns=[f"{instruction}\n{query}\n{choices}", ""]))
            rows.append(torch.tensor([tok.BOS]+tok.encode(text,boundaries=False)))
        x = torch.nn.utils.rnn.pad_sequence(rows,batch_first=True)
        if x.shape[1] > model.config.context:
            raise ValueError("Context exceeded")
        logits = model(x)[0][range(6),[len(r)-1 for r in rows]]
        logp = logits.double().log_softmax(-1)[:,labels(tok,alphabet)]
        result.append(logp.gather(1,torch.tensor(ORDERS).argsort(1)))
    return torch.stack(result)


def evaluate(model,tok):
    counts = defaultdict(Counter)
    times = defaultdict(list)
    for lang,skill,options,queries in groups():
        c = counts[lang]
        null = scores(model,tok,lang,options,"")
        correct, rule = [], []
        for gold,q in enumerate(queries):
            t = perf_counter()
            raw = scores(model,tok,lang,options,q)
            delta = (raw-null).mean(1)
            pred = winner(delta.mean(0))
            times[lang].append((perf_counter()-t)*1000)
            hit = pred==gold
            correct.append(hit)
            rule.append(lexical(options,q)==gold)
            votes = Counter(map(winner,raw.flatten(0,1)))
            votes.pop(-1,None)
            a,b = map(winner,delta)
            c.update(n=1, hit=hit, rule=rule[-1], raw=winner(raw.mean((0,1)))==gold,
                     agreement=a==b and a>=0, ties=pred<0, votes=max(votes.values(),default=0),
                     abc=a==gold, digits=b==gold, refusal=pred==2, false_refusal=pred==2 and gold!=2)
            kind = "valid" if gold!=2 else "conflict" if skill=="conflict" else "missing"
            c[kind] += hit
            c["rule_"+kind] += rule[-1]
            c["skill_"+skill] += hit
        c.update(pair=all(correct[:2]), triple=all(correct), rule_pair=all(rule[:2]),rule_triple=all(rule))
    for lang,c in counts.items():
        c["p95_ms"] = round(sorted(times[lang])[math.ceil(.95*c["n"])-1],2)
    return counts


def passes(c):
    return (c["hit"] >= max(28,c["rule"]+6) and c["pair"]>=8 and c["missing"]>=8
            and c["conflict"]==2 and c["agreement"]>=34 and c["p95_ms"]<1000)


if __name__ == "__main__":
    if len(sys.argv)==1:
        for arm in ("v3","wide","notes"):
            with TemporaryDirectory() as tmp:
                subprocess.run([sys.executable,__file__,tmp,arm],timeout=300,check=True)
    else:
        torch.set_num_threads(2)
        start,cpu = perf_counter(),process_time()
        model,tok = load_mini(rebuild(Path(sys.argv[1]),sys.argv[2]))
        ready = perf_counter()
        counts = evaluate(model,tok)
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps(dict(arm=sys.argv[2], scores=counts, kib=rss,
                              rebuild=round(ready-start,2), evaluation=round(perf_counter()-ready,2),
                              cpu=round(process_time()-cpu,2),
                              accepted=rss<1024**2 and all(map(passes,counts.values())))))
