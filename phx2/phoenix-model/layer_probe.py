"""Fixed layer diagnostics. No probe predictions enter decoding."""
from pathlib import Path
import resource
import tempfile
import time

import torch
import carry_study as c
from digit_probe import design, indices, labels, ridge
from phoenix_model.mini import PhoenixTransformer, fit, prompt
from phoenix_model.mini_chat import answer, load_mini


def swaps():
    used = {v for rows in c.groups().values() for a,b,*_ in rows for v in (a,b)}
    for i in range(8):
        a,b = 5111+i*111, 6211+i*111
        while used.intersection((a,b,a+1,b+1,a+10,b+10)):
            a,b = a+1000,b-1000
        for slot in range(4):
            x = a + (1,10,0,0)[slot]
            y = b + (0,0,1,10)[slot]
            if used.intersection((a,b,x,y)):
                raise ValueError("Exposed operand")
            for lang,form in (("en","Total these integers: {} plus {}."),
                              ("fa","این دو عدد را با هم جمع کن: {} و {}")):
                table = str.maketrans("0123456789","۰۱۲۳۴۵۶۷۸۹" if lang=="fa" else "0123456789")
                yield slot,lang,form.format(a,b).translate(table),form.format(x,y).translate(table)


def layers(net, x):
    h = net.embedding(x)
    states = [net.norm(h)]
    for block in net.blocks:
        h = h + block.attn(block.attn_norm(h))
        states.append(net.norm(h))
        h = block._feed_forward(h)
        states.append(net.norm(h))
    return states


def prefix(tok, lang, q):
    text = prompt(dict(language=lang, turns=[q,""]))
    return [tok.BOS] + tok.encode(text,boundaries=False)


@torch.no_grad()
def diagnose(net,tok):
    train,test = design()
    rows = train + test
    gold = torch.tensor([labels(a,b) for a,b,*_ in rows])
    features = []
    for *_,lang,q in rows:
        ids = prefix(tok,lang,q)
        pos = indices([i for i,t in enumerate(ids) if tok.decode([t]).isdecimal()])
        states = layers(net,torch.tensor([ids]))
        features.append(torch.stack([h[0,pos+[-1]] for h in states]))
    features = torch.stack(features)
    for j in range(9):
        local = ridge(features[:,j,:4].unbind(),len(train),gold)
        end = ridge(features[:,j,4].unbind(),len(train),gold)
        print(j,local.sum(0).tolist(),end.sum(0).tolist())

    tv, changes, correct, valid = [], [], [], []
    for slot,lang,q,r in swaps():
        x = torch.tensor([prefix(tok,lang,s) for s in (q,r)])
        diff = (x[0]!=x[1]).nonzero().flatten().tolist()
        pos = indices([i for i,t in enumerate(x[0].tolist()) if tok.decode([t]).isdecimal()])
        if diff != [pos[slot]]:
            raise ValueError("Unmatched swap")
        states = layers(net,x)
        logits = net.head(torch.stack([h[:,-1] for h in states]))
        torch.testing.assert_close(logits[-1],net(x)[0][:,-1],atol=1e-5,rtol=1e-5)
        probs = logits.softmax(-1)
        tv.append((probs[:,0]-probs[:,1]).abs().sum(-1)/2)
        pair = [answer(net,tok,s,lang,max_new_tokens=20) for s in (q,r)]
        if not changes:
            if pair[0] != answer(net,tok,q,lang,max_new_tokens=20):
                raise ValueError("Unstable control")
            print(q,r,[v["answer"] for v in pair])
        changes.append(int(logits[-1,0].argmax()!=logits[-1,1].argmax()))
        valid.append(int(all(v["status"]=="complete" for v in pair)))
        if valid[-1]:
            correct.append(int(pair[0]["answer"]!=pair[1]["answer"]))
    print("TV",torch.stack(tv).mean(0).tolist())
    print("top changed, complete pairs, changed complete",sum(changes),sum(valid),sum(correct))


def fresh():
    used = {v for rows in c.groups().values() for a,b,*_ in rows for v in (a,b)}
    import random
    values = random.Random(511).sample(sorted(set(range(100,1000))-used),64)
    for a,b in zip(values[::2],values[1::2]):
        for lang,q,*_ in c.questions("train",[(a,b,3,None,0)]):
            yield lang,q,str(a+b)


@torch.no_grad()
def bypass(model,tok):
    for skip in (False,True):
        outputs = []
        exact = 0
        for lang,q,gold in fresh():
            ids = prefix(tok,lang,q)
            pos = [i for i,t in enumerate(ids) if tok.decode([t]).isdecimal()]

            def mask(module, inputs, output):
                if skip and output.shape[1] == len(ids):
                    output = output.clone()
                    output[:,pos] = 0
                return output

            hook = model.blocks[0].down.register_forward_hook(mask)
            try:
                value = answer(model,tok,q,lang,max_new_tokens=20)["answer"]
            finally:
                hook.remove()
            outputs.append(value)
            exact += value == gold
        print("skip",skip,"exact",exact,"complete",64-outputs.count(None),"unique",len(set(outputs)))
        if not skip:
            base = outputs
        else:
            print("changed",sum(x!=y for x,y in zip(outputs,base)))


if __name__ == "__main__":
    start,cpu = time.perf_counter(),time.process_time()
    import sys
    torch.set_num_threads(2)
    if len(sys.argv) == 2:
        path = Path(sys.argv[1])
    else:
        path = Path(tempfile.mkdtemp(prefix="mini-layers-",dir="/tmp"))
        print(path,flush=True)
        c.prepare(path,c.groups(),False)
        opts = dict(seed=37, shuffle=True,digit_policy="digits-v1")
        fit(path,path/"half",160,**opts)
        fit(path,path/"end",160,resume=path/"half",**opts)
    model,tok = load_mini(path/"end")
    torch.manual_seed(37)
    diagnose(PhoenixTransformer(model.config).eval(),tok)
    diagnose(model,tok)
    bypass(model,tok)
    print(time.perf_counter()-start,time.process_time()-cpu,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
