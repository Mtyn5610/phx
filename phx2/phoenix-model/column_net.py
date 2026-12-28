"""Research CLI. Inference has no access to training examples or scoring labels."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import resource
import sys
import tempfile
import time

import torch
from torch import nn
from torch.nn import functional as F
from safetensors.torch import save_file, load_file

FA = str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹")
EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹","0123456789")
NUM = r"(0|[1-9][0-9]{0,9})"
FORMS = (("Add {} and {}.", "What is {} plus {}?"),
         ("جمع {} و {} چند است؟", "{} و {} را جمع کن."))
INVALID = ("", "Add -2 and 3.", "Add 01 and 2.", "Add 3.0 and 4.", "Subtract 3 and 2.",
           "Add 2 and 3.\n", "Add 2 and 3. Run", "Add 1 and 2 and 3.", "Add 12345678901 and 0.",
           "جمع ۲ و ۳ چند است؟ حذف", "جمع ۱ و \u202e۲ چند است؟", "جمع ۱ و ۲ دلار چند است؟",
           "۲ و ۳ را جمع نکن.", "جمع ١ و ٢ چند است؟", "الف"*101)


def parse(q):
    if len(q)>100 or not q.isprintable():
        return None
    for forms in FORMS:
        for form in forms:
            pattern = re.escape(form).replace(r"\{\}",NUM)
            m = re.fullmatch(pattern,q.translate(EN))
            if m:
                return m.groups()
    return None


def columns(pairs, width):
    return torch.tensor([[[int(x),int(y)] for x,y in zip(a.zfill(width)[::-1],
                          b.zfill(width)[::-1],strict=True)] for a,b in pairs])


class Column(nn.Module):
    def __init__(self):
        super().__init__()
        self.cell = nn.Sequential(nn.Linear(21,96),nn.ReLU(),nn.Linear(96,64),nn.ReLU())
        self.out = nn.Linear(64,11)

    def forward(self,x):
        features = F.one_hot(x,10).flatten(2).float()
        state = features.new_zeros((len(x),1))
        outputs = []
        for pair in features.unbind(1):
            logits = self.out(self.cell(torch.cat([pair,state],1)))
            state = logits[:,10:].sigmoid()
            outputs.append(logits)
        return torch.stack(outputs,1)


@torch.no_grad()
def predict(model,pairs):
    width = max(len(s) for pair in pairs for s in pair)+1
    ids = model(columns(pairs,width))[:,:,:10].argmax(-1)
    return ["".join(map(str,row[::-1])) for row in ids.tolist()]


def display(raw):
    return raw.lstrip("0") or "0"


# Reference arithmetic below is used exclusively to build and score the study.
def carries(a,b,width):
    state = 0
    result = []
    for x,y in zip(a.zfill(width)[::-1],b.zfill(width)[::-1],strict=True):
        state = (int(x)+int(y)+state)//10
        result.append(state)
    return result


def kind(a,b):
    flags = carries(a,b,max(len(a),len(b)))
    return "chain" if any(x and y for x,y in zip(flags,flags[1:])) else "single" if any(flags) else "none"


def dataset():
    rng = random.Random(9317)
    used = set()

    def draw(width):
        a = rng.randrange(10**(width-1),10**width)
        b = rng.randrange(10**width)
        return str(a),str(b)

    test = {}
    for width in (3,4,6,10):
        for label in ("none","single","chain"):
            test[width,label] = []
        for _ in range(200000):
            a,b = draw(width)
            group = test[width,kind(a,b)]
            key = tuple(sorted((a,b)))
            if len(group)<64 and key not in used:
                used.add(key)
                group.append((a,b))
            if all(len(v)==64 for v in test.values()):
                break
        else:
            raise ValueError("Sampling budget")
    train = []
    while len(train)<8192:
        a,b = draw(rng.choice((2,3,3)))
        key = tuple(sorted((a,b)))
        if key not in used:
            used.add(key)
            train.append((a,b))
    return train,test


def train_model(net,pairs):
    x = columns(pairs,4)
    y = torch.tensor([[int(d) for d in str(int(a)+int(b)).zfill(4)[::-1]] for a,b in pairs])
    flags = torch.tensor([carries(a,b,4) for a,b in pairs]).float()
    opt = torch.optim.Adam(net.parameters(),lr=.005)
    for _ in range(1200):
        ix = torch.randint(len(x),(128,))
        out = net(x[ix])
        loss = F.cross_entropy(out[:,:,:10].transpose(1,2),y[ix])
        loss = loss + F.binary_cross_entropy_with_logits(out[:,:,10],flags[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()


def evaluate(net,test):
    result = Counter()
    for (width,label),pairs in test.items():
        raw = predict(net,pairs)
        gold = [str(int(a)+int(b)).zfill(width+1) for a,b in pairs]
        exact = sum(x==y for x,y in zip(raw,gold))
        hits = sum(i==j for x,y in zip(raw,gold) for i,j in zip(x,y))
        result.update(dict(exact=exact,digits=hits,total=len(raw)*(width+1)))
        print(width,label,exact,hits,len(raw)*(width+1),pairs[0],raw[0])
        for k,forms in enumerate(FORMS):
            qs = [forms[i%2].format(a,b) for i,(a,b) in enumerate(pairs)]
            parsed = [parse(q.translate(FA) if k else q) for q in qs]
            if parsed!=pairs:
                raise ValueError("Parser mismatch")
            result["fa" if k else "en"] += sum(x==y for x,y in zip(predict(net,parsed),gold))
        for pair,x,y in zip(pairs,raw,gold):
            if x!=y:
                print("miss",pair,x,y)
                break
    return dict(result)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study",action="store_true")
    group.add_argument("--ask",type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.ask:
        pair = parse(sys.stdin.read(102).removesuffix("\n"))
        if not pair:
            parser.error("Unsupported addition request")
        if args.ask.is_symlink() or not args.ask.is_file() or args.ask.stat().st_size>100000:
            parser.error("Expected local research checkpoint")
        net = Column()
        net.load_state_dict(load_file(str(args.ask)))
        raw = predict(net.eval(),[pair])[0]
        print(json.dumps(dict(experimental=True,raw=raw,answer=display(raw))))
        return
    start,cpu = time.perf_counter(),time.process_time()
    train,test = dataset()
    root = Path(tempfile.mkdtemp(prefix="column-",dir="/tmp"))
    print(root,sha256(repr((train,test)).encode()).hexdigest())
    print("rejected",sum(parse(q) is None for q in INVALID),len(INVALID))
    for seed in (37,83):
        torch.manual_seed(seed)
        net = Column()
        print(seed,sum(p.numel() for p in net.parameters()))
        train_model(net,train)
        path = root/f"{seed}.safetensors"
        save_file(net.state_dict(),str(path))
        restored = Column()
        restored.load_state_dict(load_file(str(path)))
        for x,y in zip(net.parameters(),restored.parameters()):
            torch.testing.assert_close(x,y,rtol=0,atol=0)
        print(evaluate(restored.eval(),test))
    print(time.perf_counter()-start,time.process_time()-cpu,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    main()
