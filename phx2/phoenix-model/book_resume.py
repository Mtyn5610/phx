"""Opt-in research only. Require independently trusted manifest and resume pins."""
import argparse
from dataclasses import asdict
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import random
import re

import torch
from safetensors.torch import load, save
import book_checkpoint
from book_checkpoint import KEYS, check, digest, publish, tensors
from phoenix_model import ByteTokenizer, ModelConfig, PhoenixTransformer, mini, model, tokenizer

META = 'c27ada339cac702551ae5b7867978c158fd584b571d2e2db1cc355b938c637b1'
WEIGHTS = 'bed88c611a92cfb0e9e15f150001d6cb02453a4bf32b9dfed22c97ec701fa0a0'
SWITCH = 144
TOTAL = 384
BATCH = 8
LR = .0003


def require(ok):
    if not ok:
        raise ValueError('Incompatible or unapproved curriculum state')


def pinned(path, pin, limit):
    require(path.is_file() and not path.is_symlink())
    with path.open('rb') as f:
        raw = f.read(limit+1)
    require(0 < len(raw) <= limit and digest(raw) == pin)
    return raw


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def review(path, pin, data):
    m = json.loads(pinned(path, pin, 8192), object_pairs_hook=unique)
    require(type(m) is dict and set(m) == {
        'schema','split','rights','independent_native','unresolved','formal',
        'reviewers','groups_checked','source_sha256','data_sha256'})
    require(m['schema']=='closed-byte-1' and m['split']=='train'
            and all(m[k] is True for k in ('formal','rights','independent_native'))
            and type(m['unresolved']) is int and m['unresolved']==0
            and type(m['groups_checked']) is int and m['groups_checked']==12
            and isinstance(m['source_sha256'],str)
            and re.fullmatch('[a-f0-9]{64}',m['source_sha256']))
    ids = m['reviewers']
    require(type(ids) is list and len(ids)==2 and
            all(type(i) is str and re.fullmatch('[a-zA-Z0-9_-]{1,40}',i) for i in ids)
            and ids[0].lower()!=ids[1].lower())
    rows = json.loads(pinned(data,m['data_sha256'],2**21),object_pairs_hook=unique)
    require(type(rows) is dict and set(rows)=={'prose','qa'} and
            all(type(v) is list and 8<=len(v)<=4096 for v in rows.values()))
    tok = ByteTokenizer()
    prose, qa = [], []
    for text in rows['prose']:
        require(type(text) is str and text.strip() and len(text.encode())<=128)
        ids = tok.encode(text,boundaries=False)
        prose.append((torch.tensor([tok.BOS]+ids[:-1]), torch.tensor(ids)))
    for r in rows['qa']:
        require(type(r) is dict and set(r)=={'language','turns'} and r['language'] in ('fa','en')
                and type(r['turns']) is list and len(r['turns'])==2
                and all(type(t) is str and t.strip() for t in r['turns']))
        qa.append(mini.encode(r,tok,384))
    return prose,qa


def parent(path):
    meta = json.loads(pinned(path/'run.json',META,65536))
    cfg = ModelConfig.mini()
    require(meta['config']==asdict(cfg) and meta['format']=='phoenix-scratch-v1'
            and meta['tokenizer']=='utf8-byte-v1' and meta['weights_sha256']==WEIGHTS)
    state = load(pinned(path/'model.safetensors',WEIGHTS,4<<20))
    net = PhoenixTransformer(cfg)
    require('head.weight' not in state)
    check(state,0)
    state['head.weight'] = state['embedding.weight']
    net.load_state_dict(state,strict=True)
    return net


def schedule(plan,seed):
    # Reconstruct the same shuffled stream and Python RNG from the cursor.
    rng = random.Random(seed)
    for data,steps in zip(plan,(SWITCH,TOTAL-SWITCH)):
        order = []
        for _ in range(steps):
            if len(order)<BATCH:
                order.extend(rng.sample(range(len(data)),len(data)))
            ids,order = order[:BATCH],order[BATCH:]
            yield data,ids,rng


def describe(spec,step,rng):
    qa = step>=SWITCH
    state = dict(spec=spec,step=step,phase='qa' if qa else 'prose',
                 cursor=(step-SWITCH if qa else step)*BATCH,
                 scheduler=['constant',LR,step],python_rng=rng.getstate())
    return torch.tensor(list(json.dumps(state,sort_keys=True).encode()),dtype=torch.uint8)


def run(net,plan,pin,seed,device,stop,out,resume=None,seal=None):
    require(1<=stop<=TOTAL and seed in (211,307) and (resume is None)==(seal is None))
    if out.exists():
        raise FileExistsError(out)
    cuda = device=='cuda'
    require(device=='cpu' or (cuda and torch.cuda.device_count()==1
            and 'T4' in torch.cuda.get_device_name() and os.getenv('CUBLAS_WORKSPACE_CONFIG')==':4096:8'))
    torch.manual_seed(seed)
    net.to(device).train()
    opt = torch.optim.AdamW(net.parameters(),lr=LR,weight_decay=.01,foreach=False,fused=False)
    spec = dict(version=1,manifest=pin,parent=[META,WEIGHTS],seed=seed,config=asdict(net.config),
                device=device,gpu=torch.cuda.get_device_name() if cuda else None,
                cuda=torch.version.cuda,python=platform.python_version(),torch=str(torch.__version__),
                safetensors=importlib.metadata.version('safetensors'),threads=torch.get_num_threads(),
                adam=opt.defaults,switch=SWITCH,total=TOTAL,batch=BATCH,
                code=[digest(Path(f).read_bytes()) for f in
                      (__file__,book_checkpoint.__file__,mini.__file__,model.__file__,tokenizer.__file__)])
    stream = schedule(plan,seed)
    start = 0
    if resume:
        values = load(pinned(resume,seal,16<<20))
        expected = tensors(net,opt,empty=True)
        if cuda:
            expected['cuda_rng'] = torch.cuda.get_rng_state()
        require(set(values)==set(expected)|{'metadata'})
        for k,t in expected.items():
            require(values[k].shape==t.shape and values[k].dtype==t.dtype)
        start = int(values['embedding.weight/step'].item())
        require(0<start<stop)
        check(values,start)
        for _ in range(start):
            _,_,rng = next(stream)
        require(values['metadata'].dtype==torch.uint8 and
                torch.equal(values['metadata'],describe(spec,start,rng)))
        # No dropout or stochastic kernels: RNG must match the seeded streams.
        for k in (['rng','cuda_rng'] if cuda else ['rng']):
            require(torch.equal(values[k],expected[k]))
        torch.set_rng_state(values['rng'])
        if cuda:
            torch.cuda.set_rng_state(values['cuda_rng'])
        with torch.no_grad():
            for name,p in net.named_parameters():
                p.copy_(values[name])
                opt.state[p] = {k:values[name+'/'+k].to('cpu' if k=='step' else device) for k in KEYS}
    for _ in range(start,stop):
        data,ids,rng = next(stream)
        x,y = mini.batch([data[i] for i in ids])
        opt.zero_grad(set_to_none=True)
        net(x.to(device),y.to(device))[1].backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(),1.,error_if_nonfinite=True)
        opt.step()
    values = tensors(net,opt)
    values['metadata'] = describe(spec,stop,rng)
    if cuda:
        values['cuda_rng'] = torch.cuda.get_rng_state()
    check(values,stop)
    raw = save({k:t.cpu().contiguous() for k,t in values.items()})
    publish(out,raw)
    return digest(raw)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('parent','manifest','data','out'):
        p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--approval-sha256',required=True)
    p.add_argument('--seed',type=int,choices=[211,307],required=True)
    p.add_argument('--stop',type=int,required=True)
    p.add_argument('--device',choices=['cpu','cuda'],default='cpu')
    p.add_argument('--resume',type=Path)
    p.add_argument('--seal')
    a = p.parse_args()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    plan = review(a.manifest,a.approval_sha256,a.data)
    print(run(parent(a.parent),plan,a.approval_sha256,a.seed,a.device,a.stop,a.out,a.resume,a.seal))


if __name__=='__main__':
    main()
