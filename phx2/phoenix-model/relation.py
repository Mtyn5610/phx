"""Research comparator. Numeric references are confined to study helpers."""
import argparse
from collections import Counter
from hashlib import sha256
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
from safetensors.torch import load, save
from column_net import columns, EN, NUM

NAMES = ("less", "equal", "greater")


def parse(q):
    match = re.fullmatch(NUM+" "+NUM, q.translate(EN))
    if not match:
        raise ValueError("invalid operands")
    return match.groups()


def network():
    return nn.Sequential(nn.Linear(23,64), nn.ReLU(), nn.Linear(64,32),
                         nn.ReLU(), nn.Linear(32,3))


def encode(x,y,state):
    return torch.cat([F.one_hot(x,10), F.one_hot(y,10), F.one_hot(state,3)],1).float()


@torch.no_grad()
def predict(net, pairs):
    state = torch.ones(len(pairs), dtype=torch.long)
    for pair in columns(pairs,10).transpose(0,1):
        state = net(encode(pair[:,0],pair[:,1],state)).argmax(1)
    return state.tolist()


def restore(raw, pin):
    template = network()
    schema = save(template.state_dict())
    end = 8+int.from_bytes(schema[:8],"little")
    if sha256(raw).hexdigest()!=pin or len(raw)!=len(schema) or raw[:end]!=schema[:end]:
        raise ValueError("untrusted checkpoint")
    values = load(raw)
    if not all(torch.isfinite(t).all() for t in values.values()):
        raise ValueError("nonfinite")
    template.load_state_dict(values)
    return template.eval()


def read(path, pin):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected local weights")
    with path.open("rb") as f:
        return restore(f.read(20001), pin)


# Offline data and labels.
def gold(a,b):
    return 0 if int(a)<int(b) else 1 if int(a)==int(b) else 2


def data():
    rng = random.Random(4021)
    train = [(str(a),str(a)) for a in range(10,1000)]
    # Cross middle digits and suffix relations within three-digit examples.
    pairs = set()
    for x in range(10):
        for y in range(10):
            for u,v in ((1,2),(1,1),(2,1)):
                pairs.add((f"3{x}{u}", f"7{y}{v}"))
    for a in rng.sample([a for a in range(10,999) if a%10!=9], 330):
        pairs.add((str(a),str(a+1)))
    while len(pairs)<990:
        lo,hi = rng.choice(((10,100),(100,1000)))
        a,b = sorted(rng.sample(range(lo,hi),2))
        pairs.add((str(a),str(b)))
    for a,b in sorted(pairs):
        train.extend([(a,b),(b,a)])
    edges = [("0","0"),("1","1"),("9999999999","9999999999")]
    for a,b in [("0","1"),("0","9999999999"),("1","9999999999"),
                ("9999999998","9999999999"),("1000000000","1000000001")]:
        edges.extend([(a,b),(b,a)])
    for w in range(1,10):
        a,b = str(10**w-1),str(10**w)
        edges.extend([(a,b),(b,a)])
    test = []
    for w in (4,6,10):
        low,high = 10**(w-1),10**w
        for a in rng.sample(range(low+2,high-2),192):
            test.append((str(a),str(a)))
        for group in range(3):
            seen = set()
            while len(seen)<64:
                a,b = sorted(rng.sample(range(low+2, high-2),2))
                if group == 0:
                    if a%10==9:
                        continue
                    b = a+1
                elif group == 1:
                    a -= a%10
                    b = a+rng.randint(2,9)
                elif str(a)[0] == str(b)[0]:
                    continue
                if (str(a),str(b)) not in edges:
                    seen.add((a,b))
            for a,b in sorted(seen):
                test.extend([(str(a),str(b)),(str(b),str(a))])
    return train,test,edges


def fit(net, train):
    rows = set()
    for a,b in train:
        state = 1
        for i in range(1,len(a)+1):
            target = gold(a[-i:], b[-i:])
            rows.add((int(a[-i]),int(b[-i]),state,target))
            state = target
    x,y,s,target = torch.tensor(sorted(rows)).T
    inputs = encode(x,y,s)
    opt = torch.optim.Adam(net.parameters(),lr=.004)
    for _ in range(1200):
        ix = torch.randint(len(rows),(128,))
        loss = F.cross_entropy(net(inputs[ix]), target[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()
    return len(rows)


def score(net,test,edges):
    hits = Counter()
    for (a,b),out in zip(test,predict(net,test),strict=True):
        label = gold(a,b)
        hits[len(a),label] += int(out==label)
    edge = sum(out==gold(a,b) for (a,b),out in zip(edges,predict(net,edges),strict=True))
    print(sorted(hits.items()),edge,len(edges))
    return len(hits)==9 and min(hits.values())>=191 and edge==len(edges)


def study():
    start = time.process_time()
    train,test,edges = data()
    root = Path(tempfile.mkdtemp(prefix="relation-"))
    print(root,sha256(repr((train,test,edges)).encode()).hexdigest())
    for seed in (37,83):
        torch.manual_seed(seed)
        net = network()
        print(seed,"initial")
        score(net,test,edges)
        count = fit(net,train)
        raw = save(net.state_dict())
        path = root/f"{seed}.safetensors"
        path.write_bytes(raw)
        pin = sha256(raw).hexdigest()
        fresh = read(path,pin)
        if not all(torch.equal(x,y) for x,y in zip(net.parameters(),fresh.parameters(),strict=True)):
            raise ValueError("reload mismatch")
        print(seed, count, sum(p.numel() for p in net.parameters()), len(raw),pin)
        print("pass",score(fresh,test,edges))
    print(time.process_time()-start,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--study",action="store_true")
    mode.add_argument("--ask",type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.study:
        study()
    else:
        try:
            pair = parse(sys.stdin.read(32).removesuffix("\n"))
            print(NAMES[predict(read(args.ask,args.sha256),[pair])[0]])
        except (ValueError,OSError):
            parser.error("invalid pair or checkpoint")
