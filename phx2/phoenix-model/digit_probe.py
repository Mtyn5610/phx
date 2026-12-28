"""One seed-37 direct reproduction; diagnostic features never feed generation."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import carry_study as c


def labels(a, b):
    return [a%10, a//10%10, b%10, b//10%10]


def indices(pos):
    m = len(pos)//2
    return [pos[m-1], pos[m-2], pos[-1], pos[-2]]


def design():
    data = c.groups()
    train, test = [], []
    for split, dest in (("train",train), ("test",test)):
        for a,b,w,k,i in data[split]:
            for form in (("train",) if split=="train" else ("train","test")):
                for j in ([i%2] if split=="train" else [0,1]):
                    for lang,q,*_ in c.questions(form, [(a,b,w,k,j)]):
                        dest.append((a,b,w,k,form,j,lang,q))
    return train, test


def ridge(items, n, gold):
    import torch
    z = torch.stack(items).double()
    z -= z[:n].mean(0)
    z /= z[:n].square().mean(0).sqrt().clamp_min(1e-6)
    pred = []
    for i in range(4):
        x = z[:,i] if z.ndim==3 else z
        x = torch.cat([x,torch.ones(len(x),1)],1)
        t = x[:n]
        weights = torch.linalg.solve(t.T@t + torch.eye(x.size(1))*10,
                                    t.T@torch.nn.functional.one_hot(gold[:n,i],10).double())
        pred.append((x[n:]@weights).argmax(1))
    ok = torch.stack(pred,1)==gold[n:]
    return ok


def run(path):
    import torch
    from phoenix_model.mini import encode, fit, PhoenixTransformer
    from phoenix_model.mini_chat import answer, load_mini
    data = c.groups()
    c.prepare(path, data, False)
    opts = dict(seed=37, shuffle=True, digit_policy="digits-v1")
    fit(path,path/"half",160,**opts)
    fit(path,path/"end",160,resume=path/"half",**opts)
    model,tok = load_mini(path/"end")
    torch.manual_seed(37)
    random_model = PhoenixTransformer(model.config).eval()
    train,test = design()
    rows = train + test
    n = len(train)
    gold = torch.tensor([labels(a,b) for a,b,*_ in rows])
    features = {k: [] for k in ("template","bag","aligned","random_local","local","random_end","end")}
    outputs = []
    prefixes = {}
    with torch.no_grad():
        for a,b,w,k,form,j,lang,q in rows:
            x,y = encode(dict(language=lang, turns=[q,"0"]),tok,384)
            prefix = x[:int((y==-100).sum())+1]
            if tok.decode(x[len(prefix):].tolist()) != "0":
                raise ValueError("Expected single target digit")
            prefixes[q] = prefix
            x = prefix
            digits = [(i,int(s)) for i,t in enumerate(x.tolist())
                      if (s:=tok.decode([t])).isdecimal()]
            if [d for _,d in digits] != list(map(int,str(a)+str(b))):
                raise ValueError("Digit boundaries")
            pos = indices([i for i,_ in digits])
            template = [int(lang=="fa"),j,int(form=="test"),w,len(x),*pos]
            features["template"].append(torch.tensor(template))
            features["bag"].append(torch.bincount(x,minlength=tok.VOCAB_SIZE))
            features["aligned"].append(torch.nn.functional.one_hot(x[pos],tok.VOCAB_SIZE))
            for name,net in (("random_",random_model),("",model)):
                states = []
                handle = net.norm.register_forward_hook(lambda m,i,o: states.append(o[0]))
                net(prefix[None])
                handle.remove()
                features[name+"local"].append(states[0][pos])
                features[name+"end"].append(states[0][-1])
    for name,items in features.items():
        ok = ridge(items, n, gold)
        print(name,ok.sum(0).tolist(), "all", ok.all(1).sum().item(),
              "by form,width", [ok[[r[4]==f and r[2]==w for r in test]].sum().item()
                                for f in ("train","test") for w in (2,3,4)])
    for a,b,w,k,form,j,lang,q in test:
        captured = []
        hook = model.embedding.register_forward_pre_hook(lambda m,x: captured.append(x[0]))
        reply = answer(model,tok,q,lang,max_new_tokens=20)
        hook.remove()
        if not torch.equal(captured[0].flatten(),prefixes[q]):
            raise RuntimeError("Prefix mismatch")
        outputs.append(reply["answer"])
        if form=="test" and j==0 and lang=="en" and (a,b) in ((353,146),(162,337),(52,12),(52,17)):
            print(q, reply["answer"])
    print("unique states and outputs",len(torch.stack(features["end"][n:]).unique(dim=0)),len(set(outputs)))
    print("exact",sum(v==str(r[0]+r[1]) for r,v in zip(test,outputs)))
    print("constant across forms",sum(len(set(outputs[i:i+8]))==1 for i in range(0,len(test),8)))
    for i in (0,1):
        lang,q = test[i][-2:]
        cmd = [sys.executable,"-B","-m","phoenix_model.mini_chat","--run",str(path/"end"),
               "--language",lang,"--confirm-experimental"]
        if json.loads(subprocess.check_output(cmd,input=q.encode()))["answer"] != outputs[i]:
            raise RuntimeError("CLI mismatch")
    print("CLI OK")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder))
