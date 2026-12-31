"""Independent bilingual toy experiment. No external inputs or saved weights."""
import json
import random
import re
import resource
import time

import torch
from torch import nn
from torch.nn import functional as F
import set_copy as base

LEX = {
    "en": ("wood iron silk copper stone paper rubber glass wool clay",
           "box vase cup tray hat bell mat bowl lamp tool", "active revoked",
           "fetch identify select", "serial mark number"),
    "fa": ("چوب آهن ابریشم مس سنگ کاغذ لاستیک شیشه پشم رس",
           "جعبه گلدان فنجان سینی کلاه زنگ حصیر کاسه چراغ ابزار", "فعال لغوشده",
           "بیاور بشناس برگزین", "سریال علامت شماره"),
}
LAYOUT = (((1,0,2,4,3), (4,2,1,0,3)), ((0,3,2,1,4), (2,4,0,3,1)),
          ((4,0,3,1,2), (2,1,3,0,4)))
GRID = (0., .5, .6, .7, .8, .9, .95, .99, 1.)


def generate(split):
    rng = random.Random(9101 + split)
    start = 100000 + 100000 * split
    numbers = iter(rng.sample(range(start, start + 100000), 9600))
    offsets = (range(6), range(6,8), range(8,10))[split]
    pairs = [(a,b) for a in range(10) for b in range(10) if (b-a)%10 in offsets]
    for lang, lex in LEX.items():
        materials, objects, status, verbs, nouns = [s.split() for s in lex]
        for a,b in pairs:
            q = [materials[a], objects[b]]
            q.insert(split, verbs[split])
            for _ in range((4,2,2)[split]):
                for kind in base.KINDS:
                    slots = [rng.choice([p for p in pairs if p[axis]==key and p!=(a,b)])
                             for axis,key in enumerate((a,b))]
                    slots += rng.sample([p for p in pairs if p[0]!=a and p[1]!=b], 2)
                    cards = [(p, rng.randrange(2)) for p in slots]
                    if kind != "missing":
                        cards[2] = ((a,b), int(kind!="negated"))
                    if kind in ("corrected", "conflict"):
                        cards[3] = ((a,b), int(kind=="conflict"))
                    rng.shuffle(cards)
                    lines, labels, eligible = [], [], []
                    for (i,j), valid in cards:
                        value = str(next(numbers))
                        if lang=="fa":
                            value = value.translate(base.DIGITS)
                        match = int((i,j)==(a,b))
                        labels.append((match, valid))
                        if match and valid:
                            eligible.append(value)
                        parts = materials[i], objects[j], status[1-valid], nouns[split], value
                        lines.append(" ".join(parts[k] for k in rng.choice(LAYOUT[split])))
                    answer = eligible[0] if len(eligible)==1 else None
                    yield (lang, kind, " ".join(q), lines, answer), labels


def rule(row, aware):
    lang, _, q, lines, _ = row
    bad = LEX[lang][2].split()[1]
    hits = [i for i,line in enumerate(lines) if len(set(q.split()) & set(line.split()))==2
            and not (aware and bad in line.split())]
    return hits[0] if len(hits)==1 else 4


def decide(probs, threshold):
    confidence, idx = probs.max(1)
    return idx.masked_fill(confidence < threshold, 4)


def calibrate(probs, y, conflict):
    def cost(t):
        pred = decide(probs,t)
        penalty = torch.where(pred==4, 1, torch.where(conflict,20,5))
        return int(((pred!=y)*penalty).sum())
    return min(GRID, key=cost)


def fit(seed, name, train, labels, val, conflict):
    start = time.perf_counter()
    torch.manual_seed(seed)
    model = base.Decoder(name=="matched") if name in ("decoder","matched") else base.SetCopy()
    params = list(model.parameters())
    if name=="aux":
        # Observe the original per-row representation without changing its forward path.
        head = nn.Linear(16,2)
        params.extend(head.parameters())
        hidden = []
        hook = model.row.register_forward_hook(lambda module, args, output: hidden.append(output))
    opt = torch.optim.AdamW(params, lr=.003)
    sampler = torch.Generator().manual_seed(seed)
    best = float("inf")
    for epoch in range(1,17):
        model.train()
        for idx in torch.randperm(len(train[2]),generator=sampler).split(32):
            x,m,y = (t[idx] for t in train)
            opt.zero_grad()
            loss = F.cross_entropy(model(x,m),y)
            if name=="aux":
                loss = loss + F.binary_cross_entropy_with_logits(head(hidden.pop()), labels[idx])
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            score = F.cross_entropy(model(*val[:2]), val[2]).item()
            if name=="aux":
                hidden.clear()
            if score < best:
                best, step = score, epoch
                saved = {k:v.clone() for k,v in model.state_dict().items()}
    if name=="aux":
        hook.remove()
    model.load_state_dict(saved)
    with torch.no_grad():
        t = calibrate(model(*val[:2]).softmax(1), val[2], conflict)
    return model, dict(seed=seed, name=name, epoch=step, val=round(best,6), threshold=t,
                       seconds=round(time.perf_counter()-start,3))


def study():
    torch.set_num_threads(1)
    start = time.perf_counter()
    train, labels = zip(*generate(0))
    validation = [row for row,_ in generate(1)]
    vocab = {w:i for i,w in enumerate(sorted({w for _,_,q,lines,_ in train
             for w in re.sub(r"\d+", "#", " ".join([q]+lines)).split()}),1)}
    assert len(vocab)<128
    inputs = (base.encode(train,vocab), torch.tensor(labels,dtype=torch.float),
              base.encode(validation,vocab), torch.tensor([r[1]=="conflict" for r in validation]))
    frozen = []
    for seed in (42,173):
        for name in ("decoder","matched","set","aux"):
            frozen.append(fit(seed,name,*inputs))
            print(json.dumps(frozen[-1][1]),flush=True)
    dev = [row for row,_ in generate(2)]
    x,m,_ = base.encode(dev,vocab)
    for aware in (False,True):
        print("rule",aware,json.dumps(base.evaluate(dev,[rule(row,aware) for row in dev])))
    with torch.no_grad():
        for model, report in frozen:
            probs = model(x,m).softmax(1)
            for mode,t in (("raw",0.),("cal",report["threshold"])):
                scores = base.evaluate(dev,decide(probs,t).tolist())
                print(report["seed"],report["name"],mode,json.dumps(scores))
    print("wall CPU peak_KiB",time.perf_counter()-start,time.process_time(),
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    study()
