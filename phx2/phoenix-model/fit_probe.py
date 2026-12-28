"""Read-only train-fit audit plus one optional scratch memorization check."""
from collections import Counter
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

import torch
import carry_study as c
from phoenix_model.mini import encode, fit, read_rows, prompt, PhoenixTransformer, validation
from phoenix_model.mini_chat import answer, load_mini
from phoenix_model.evaluate import digest

SHA = "ff344d01103f44d3aeb7ed1a68d308c1e20ac1478b8a7cdb91639b9f7d8d46e8"


def panels():
    data = c.groups()
    return [list(c.questions(form, [r for r in data[split] if r[2] <= 3]))
            for split in ("train","test") for form in ("train","test")]


def small():
    counts = Counter()
    sums = set()
    rows = []
    for a,b,w,k,i in c.groups()["train"]:
        if counts[w,k] < 4 and a+b not in sums:
            rows.append((a,b,w,k,i))
            sums.add(a+b)
            counts[w,k] += 1
    return rows


@torch.no_grad()
def measure(model,tok,rows):
    outputs, hits, totals = Counter(), Counter(), Counter()
    exact = forced = 0
    nll = 0.
    for lang,q,a,b,*_ in rows:
        gold = str(a+b)
        row = dict(language=lang,turns=[q,gold])
        x,y = encode(row,tok,model.config.context)
        before = [tok.BOS]+tok.encode(prompt(row),boundaries=False)
        digits = [ord(d) for d in gold]
        if (x.tolist()!=before+digits or y.tolist()!=[-100]*(len(before)-1)+digits+[tok.EOS]
                or tok.decode(before)!=prompt(row)):
            raise ValueError("Alignment or alphabet")
        logits,loss = model(x[None],y[None])
        active = logits[0,y!=-100]
        targets = y[y!=-100]
        ce = -active.log_softmax(-1).gather(1,targets[:,None]).flatten()
        torch.testing.assert_close(ce.mean(),loss)
        nll += ce.sum().item()
        correct = active.argmax(-1)==targets
        for i,ok in enumerate(correct.tolist()):
            key = "EOS" if i==len(digits) else str(i+1)
            totals[key] += 1
            hits[key] += int(ok)
        forced += int(correct.all())
        out = answer(model,tok,q,lang,max_new_tokens=20)["answer"]
        outputs[out] += 1
        exact += out==gold
    n = len(rows)
    entropy = -sum(k/n*math.log2(k/n) for k in outputs.values())
    print(n, exact, forced, round(nll/sum(totals.values()),4), dict(hits), dict(totals),
          len(outputs)-int(None in outputs), outputs[None], outputs.most_common(2), round(entropy,3),flush=True)
    return exact


def sanity():
    data = c.groups()
    data["train"] = small()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        c.prepare(root,data,False)
        run = root/"tiny"
        fit(root,run,640,seed=37,shuffle=True,digit_policy="digits-v1")
        model,tok = load_mini(run)
        rows = list(c.questions("train",data["train"]))
        measure(model,tok,rows)
        for lang,q,*_ in rows[:2]:
            cmd = [sys.executable,"-B","-m","phoenix_model.mini_chat","--run",str(run),
                   "--language",lang,"--confirm-experimental"]
            reply = json.loads(subprocess.check_output(cmd,input=q.encode(),timeout=20))
            if reply != answer(model,tok,q,lang):
                raise RuntimeError("CLI mismatch")
            print(lang,q,reply["answer"])


def audit(path):
    if digest(path/"end"/"model.safetensors") != SHA:
        raise ValueError("Wrong checkpoint")
    model,tok = load_mini(path/"end")
    train, paraphrase, operands, both = panels()
    saved = read_rows(path,"train")
    if [(r["language"],*r["turns"]) for r in saved] != [(l,q,str(a+b)) for l,q,a,b,*_ in train]:
        raise ValueError("Training set mismatch")
    encoded = [encode(r,tok,384) for r in saved]
    for name,steps in (("half",160),("end",320)):
        meta = json.loads((path/name/"run.json").read_text())["metrics"]
        ids = []
        for epoch in range(math.ceil(steps/86)):
            order = torch.randperm(512,generator=torch.Generator().manual_seed(37+epoch))
            ids.extend(order[:6*min(86,steps-86*epoch)].tolist())
        if len(ids)!=meta["examples"] or sum(int((encoded[i][1]!=-100).sum()) for i in ids)!=meta["target_tokens"]:
            raise ValueError("Sampling mismatch")
        print(name,Counter(Counter(ids).values()))
    torch.manual_seed(37)
    initial = PhoenixTransformer(model.config).eval()
    print("initial validation", validation(initial,[encode(r,tok,384) for r in read_rows(path,"val")]))
    measure(initial.eval(),tok,train)
    half,ht = load_mini(path/"half")
    measure(half,ht,train)
    for group in (train,paraphrase,operands,both):
        measure(model,tok,group)


if __name__=="__main__":
    torch.set_num_threads(2)
    start,cpu = time.perf_counter(),time.process_time()
    if sys.argv[1]=="--tiny":
        sanity()
    else:
        audit(Path(sys.argv[1]))
    print(time.perf_counter()-start,time.process_time()-cpu,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
