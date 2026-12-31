"""Research-only shared addition/subtraction cell. No arithmetic oracle in predict."""
import argparse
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
import column_net as old

SUB = (("What is {} minus {}?", "Subtract the second from the first: {}, {}."),
       ("{} منهای {} چند است؟", "از {} عدد {} را کم کن."))
BAD = old.INVALID + ("What is 1 minus 2?", "از ۳ عدد ۴ را کم کن.", "What is 01 minus 0?",
                     "What is 1 minus -1?", "۲ منهای ۱ چند است؟ اجرا", "What is 3 minus 1.0?",
                     "از ۱۰۰۰۰۰۰۰۰۰۰ عدد ۱ را کم کن.", "What is 3 minus 2 plus 1?")
EDGES = [("0","0"),("9","0"),("7","7"),("10000","1"),("1000000000","1"),
         ("9999999999","9999999999"),("9999999999","1"),("700000","0")]


def parse(q):
    if len(q)>100 or not q.isprintable():
        return None
    pair = old.parse(q)
    if pair:
        return (0,*pair)
    for forms in SUB:
        for form in forms:
            match = re.fullmatch(re.escape(form).replace(r"\{\}",old.NUM),q.translate(old.EN))
            if match:
                a,b = match.groups()
                if (len(a),a)>=(len(b),b):
                    return 1,a,b
    return None


class Dual(nn.Module):
    def __init__(self):
        super().__init__()
        self.cell = nn.Sequential(nn.Linear(23,128),nn.ReLU(),nn.Linear(128,96),nn.ReLU())
        self.out = nn.Linear(96,11)

    def forward(self,x,op):
        operation = F.one_hot(op,2).float()
        digits = F.one_hot(x,10).flatten(2).float()
        state = digits.new_zeros((len(x),1))
        outputs = []
        for pair in digits.unbind(1):
            logits = self.out(self.cell(torch.cat([pair,operation,state],1)))
            state = logits[:,10:].sigmoid()
            outputs.append(logits)
        return torch.stack(outputs,1)


@torch.no_grad()
def predict(net,requests):
    pairs = [(a,b) for _,a,b in requests]
    width = max(len(s) for p in pairs for s in p)+1
    logits = net(old.columns(pairs,width),torch.tensor([r[0] for r in requests]))
    return ["".join(map(str,r[::-1])) for r in logits[:,:,:10].argmax(-1).tolist()]


# Offline supervision and evaluation only.
def flags(op,a,b,width):
    if not op:
        return old.carries(a,b,width)
    state = 0
    states = []
    for x,y in zip(a.zfill(width)[::-1],b.zfill(width)[::-1],strict=True):
        state = int(int(x)-state<int(y))
        states.append(state)
    return states


def kind(op,a,b):
    f = flags(op,a,b,max(len(a),len(b)))
    return "chain" if any(x and y for x,y in zip(f,f[1:])) else "isolated" if any(f) else "none"


def dataset():
    prior,regression = old.dataset()
    used = {tuple(sorted(p)) for p in prior+EDGES}
    used.update(tuple(sorted(p)) for group in regression.values() for p in group)
    rng = random.Random(68021)

    def draw(w):
        return rng.randrange(10**(w-1),10**w),rng.randrange(10**w)

    test = {}
    for op in (0,1):
        for w in (3,4,6,10):
            buckets = {k:[] for k in ("none","isolated","chain")}
            for _ in range(200000):
                a,b = draw(w)
                if op and a<b:
                    a,b = b,a
                pair = str(a),str(b)
                key = tuple(sorted(pair))
                bucket = buckets[kind(op,*pair)]
                if len(bucket)<64 and key not in used:
                    bucket.append(pair)
                    used.add(key)
                if all(len(v)==64 for v in buckets.values()):
                    break
            else:
                raise ValueError("Sampling budget exceeded")
            for k,v in buckets.items():
                test[op,w,k] = v
    train = []
    while len(train)<12288:
        a,b = map(str,draw(rng.choice((2,3,3))))
        key = tuple(sorted((a,b)))
        if key not in used:
            train.append((a,b))
            used.add(key)
    return train,test,regression


def gold(op,a,b):
    return str(int(a)-int(b) if op else int(a)+int(b))


def fit(net,pairs, *, optimizer=None, steps=2400):
    rows = [(0,a,b) for a,b in pairs] + [(1,*sorted(p,key=int,reverse=True)) for p in pairs]
    x = old.columns([(a,b) for _,a,b in rows],4)
    op = torch.tensor([r[0] for r in rows])
    y = torch.tensor([[int(d) for d in gold(*r).zfill(4)[::-1]] for r in rows])
    state = torch.tensor([flags(*r,4) for r in rows]).float()
    opt = optimizer if optimizer is not None else torch.optim.Adam(net.parameters(),lr=.004)
    for _ in range(steps):
        ix = torch.randint(len(rows),(192,))
        out = net(x[ix],op[ix])
        loss = F.cross_entropy(out[:,:,:10].transpose(1,2),y[ix])
        loss += F.binary_cross_entropy_with_logits(out[:,:,10],state[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()


def score(net,op,w,pairs):
    rows = [(op,a,b) for a,b in pairs]
    expected = [gold(*r).zfill(w+1) for r in rows]
    raw = predict(net,rows)
    results = [sum(x==y for x,y in zip(raw,expected))]
    for lang,forms in enumerate((SUB if op else old.FORMS)):
        qs = [forms[i%2].format(a,b) for i,(a,b) in enumerate(pairs)]
        parsed = [parse(q.translate(old.FA) if lang else q) for q in qs]
        if parsed!=rows:
            raise ValueError("Parser mismatch")
        results.append(sum(x==y for x,y in zip(predict(net,parsed),expected)))
    misses = [(p,r,y) for p,r,y in zip(pairs,raw,expected) if r!=y]
    return results,misses[:1],raw[0]


def study():
    start,cpu = time.perf_counter(),time.process_time()
    train,test,reg = dataset()
    root = Path(tempfile.mkdtemp(prefix="dual-column-",dir="/tmp"))
    print(root,sha256(repr((train,test,reg)).encode()).hexdigest(),flush=True)
    print("rejected",sum(parse(q) is None for q in BAD),len(BAD))
    for seed in (37,83):
        torch.manual_seed(seed)
        net = Dual()
        fit(net,train)
        path = root/f"{seed}.safetensors"
        save_file(net.state_dict(),str(path))
        restored = Dual().eval()
        restored.load_state_dict(load_file(str(path)))
        for x,y in zip(net.parameters(),restored.parameters()):
            torch.testing.assert_close(x,y,rtol=0,atol=0)
        print(seed,sum(p.numel() for p in net.parameters()))
        for (op,w,k),pairs in test.items():
            print("fresh",op,w,k,score(restored,op,w,pairs))
        for (w,k),pairs in reg.items():
            print("regression",w,k,score(restored,0,w,pairs))
        for op in (0,1):
            for a,b in EDGES:
                print("edge",op,a,b,score(restored,op,max(len(a),len(b)),[(a,b)]))
    print(time.perf_counter()-start,time.process_time()-cpu,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study",action="store_true")
    group.add_argument("--ask",type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.ask:
        request = parse(sys.stdin.read(102).removesuffix("\n"))
        if request is None:
            parser.error("Unsupported request")
        if args.ask.is_symlink() or not args.ask.is_file() or args.ask.stat().st_size>100000:
            parser.error("Expected private dual checkpoint")
        model = Dual()
        model.load_state_dict(load_file(str(args.ask)))
        raw = predict(model.eval(),[request])[0]
        print(json.dumps(dict(experimental=True,raw=raw,answer=old.display(raw))))
    else:
        study()
