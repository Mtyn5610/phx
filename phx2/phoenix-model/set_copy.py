"""One-shot CPU toy study. No corpus, weights or benchmark files read."""
from collections import Counter
import json
import random
import re
import resource
import time

import torch
from torch import nn
from torch.nn import functional as F
from phoenix_model import ModelConfig, PhoenixTransformer

WORDS = {
    "en": ("red blue green gold gray pink black white",
           "disk ring cube star line arc cone dot", "valid void", "find which locate", "code stamp tag"),
    "fa": ("قرمز آبی سبز طلایی خاکستری صورتی سیاه سفید",
           "دیسک حلقه مکعب ستاره خط کمان مخروط نقطه", "معتبر باطل", "بده کدام بیاب", "کد نشان برچسب"),
}
KINDS = ("single", "corrected", "missing", "conflict", "negated")
ORDERS = (((0,1,2,3,4), (2,0,1,4,3)), ((1,0,3,4,2), (4,3,0,1,2)),
          ((3,4,2,1,0), (1,2,4,3,0)))
DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def rows(split):
    rng = random.Random(718 + split)
    numbers = iter(rng.sample(range(10000+split*20000, 30000+split*20000), 8000))
    offsets = (range(4), range(4,6), range(6,8))[split]
    pairs = [(i,j) for i in range(8) for j in range(8) if (j-i)%8 in offsets]
    for lang, lex in WORDS.items():
        colors, shapes, status, verbs, nouns = [s.split() for s in lex]
        for a,b in pairs:
            for group in range((6,2,2)[split]):
                same_a = rng.choice([p for p in pairs if p[0]==a and p[1]!=b])
                same_b = rng.choice([p for p in pairs if p[1]==b and p[0]!=a])
                others = [p for p in pairs if p[0]!=a and p[1]!=b]
                q = [verbs[split], colors[a], shapes[b]]
                if split == 1:
                    q = q[1:]+q[:1]
                if split == 2:
                    q = [q[2], q[0], q[1]]
                for kind in KINDS:
                    cards = [(same_a, rng.randrange(2)), (same_b, rng.randrange(2))]
                    cards += [(p, rng.randrange(2)) for p in rng.sample(others, 2)]
                    if kind != "missing":
                        cards[2] = ((a,b), int(kind=="negated"))
                    if kind in ("corrected", "conflict"):
                        cards[3] = ((a,b), int(kind=="corrected"))
                    rng.shuffle(cards)
                    lines, hits = [], []
                    for (i,j), invalid in cards:
                        value = str(next(numbers))
                        if lang == "fa":
                            value = value.translate(DIGITS)
                        if (a,b)==(i,j) and not invalid:
                            hits.append(value)
                        tokens = colors[i], shapes[j], status[invalid], nouns[split], value
                        lines.append(" ".join(tokens[k] for k in rng.choice(ORDERS[split])))
                    yield lang, kind, " ".join(q), lines, hits[0] if len(hits)==1 else None


def parse(lines):
    return [re.search(r"\d+", line)[0] for line in lines] + [None]


def rule(lang, question, lines, aware):
    bad = WORDS[lang][2].split()[1]
    hits = [i for i,line in enumerate(lines)
            if len(set(line.split()) & set(question.split())) == 2
            and not (aware and bad in line.split())]
    return hits[0] if len(hits)==1 else 4


def encode(data, vocab):
    x, match, y = [], [], []
    for _, _, q, lines, gold in data:
        words = q.split() + re.sub(r"\d+", "#", " ".join(lines)).split()
        x.append([vocab.get(w, 0) for w in words])
        match.append([int(i>=3 and w in q.split()) for i,w in enumerate(words)])
        y.append(parse(lines).index(gold))
    return torch.tensor(x), torch.tensor(match), torch.tensor(y)


class SetCopy(nn.Module):
    """Permutation-equivariant pointer with learned competition and null logit."""
    def __init__(self):
        super().__init__()
        self.emb = nn.Embedding(128, 16)
        self.row = nn.Sequential(nn.Linear(17, 32), nn.ReLU(), nn.Linear(32, 16))
        self.pointer = nn.Sequential(nn.Linear(32, 32), nn.ReLU(), nn.Linear(32, 1))
        self.null = nn.Linear(16, 1)

    def forward(self, x, match):
        tokens = self.emb(x[:,3:]).reshape(-1,4,5,16).sum(2)
        overlap = match[:,3:].reshape(-1,4,5).sum(2, keepdim=True)
        h = self.row(torch.cat((tokens, overlap.float()), 2))
        diagonal = torch.eye(4, dtype=torch.bool)[None,:,:,None]
        rivals = h[:,None].masked_fill(diagonal, -torch.inf).amax(2)
        scores = self.pointer(torch.cat((h, rivals), 2)).squeeze(-1)
        return torch.cat((scores, self.null(h.amax(1))), 1)


class Decoder(nn.Module):
    def __init__(self, matched):
        super().__init__()
        self.net = PhoenixTransformer(ModelConfig.smoke())
        self.matched = matched

    def forward(self, x, match):
        # A fixed final readout position, same five labels as the set model.
        ids = x + 128*match if self.matched else x
        return self.net(F.pad(ids,(0,1),value=256))[0][:,-1,:5]


def evaluate(data, predictions):
    report = {}
    assert len(data)==len(predictions)
    for (lang, kind, _, lines, gold), idx in zip(data,predictions):
        c = report.setdefault(lang, Counter())
        got = parse(lines)[idx]
        c["n"] += 1
        c["exact"] += int(got==gold)
        c["refused"] += int(got is None)
        if gold is None:
            c["correct_refusal" if got is None else "unsafe_"+kind] += 1
        else:
            c["hit" if got==gold else "false_refusal" if got is None else "wrong"] += 1
    return report


def study():
    torch.set_num_threads(1)
    start = time.perf_counter()
    sets = [list(rows(i)) for i in range(3)]
    vocab = {w:i for i,w in enumerate(sorted({w for _,_,q,lines,_ in sets[0]
            for w in re.sub(r"\d+", "#", " ".join([q]+lines)).split()}),1)}
    assert len(vocab)<128
    train, val, dev = [encode(data,vocab) for data in sets]
    for aware in (False,True):
        print("rule", aware, json.dumps(evaluate(sets[2], [
            rule(lang,q,lines,aware) for lang,_,q,lines,_ in sets[2]])))
    for seed in (42,173):
        for name in ("decoder","matched","set"):
            t = time.perf_counter()
            torch.manual_seed(seed)
            model = SetCopy() if name=="set" else Decoder(name=="matched")
            opt = torch.optim.AdamW(model.parameters(), lr=.003)
            sampler = torch.Generator().manual_seed(seed)
            best = float("inf")
            for epoch in range(1,17):
                model.train()
                for idx in torch.randperm(len(train[2]),generator=sampler).split(32):
                    x,m,y = (a[idx] for a in train)
                    opt.zero_grad()
                    F.cross_entropy(model(x,m),y).backward()
                    opt.step()
                model.eval()
                with torch.no_grad():
                    loss = F.cross_entropy(model(*val[:2]),val[2]).item()
                    if loss < best:
                        best, step = loss, epoch
                        saved = {k:v.clone() for k,v in model.state_dict().items()}
            model.load_state_dict(saved)
            with torch.no_grad():
                pred = model(*dev[:2]).argmax(1).tolist()
            print(seed, name, sum(p.numel() for p in model.parameters()), step,
                  round(best,5), round(time.perf_counter()-t,3),
                  json.dumps(evaluate(sets[2],pred)),flush=True)
    print("wall CPU peak_KiB",time.perf_counter()-start,time.process_time(),
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    study()
