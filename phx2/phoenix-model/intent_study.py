"""Closed synthetic intent experiment. No model-driven dispatch or saved weights."""
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
import resource
import sys
import time

import torch
from torch import nn
from torch.nn import functional as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phoenix-client"))
from mini_client import offline

SKILLS = ("reject", "workday", "units", "guide")
TOPICS = {
    "en": ("features privacy shifts duration vault limits setup network",
           "backup workday accuracy launch", "capabilities internet timesheet passphrase"),
    "fa": ("امکانات خصوصی شیفت مدت خزانه محدودیت شروع شبکه",
           "پشتیبان کارکرد دقت اجرا", "قابلیت اینترنت بازه گذرواژه"),
}
PAIRS = {
    "en": ("meters centimeters|grams kilograms|hours minutes|inches feet",
           "miles kilometers|seconds days", "celsius fahrenheit|millimeters metres"),
    "fa": ("متر سانتیمتر|گرم کیلوگرم|ساعت دقیقه|اینچ فوت",
           "مایل کیلومتر|ثانیه روز", "سلسیوس فارنهایت|میلیمتر سانتی‌متر"),
}
# Each split owns its outer paraphrases, polarity, conjunction and request type.
FRAMES = {
    "en": (
        ("Please handle {}", "I need help with {}", "{} please",
         "Do not handle {}", "{} and also {}", "Send {} to a contact", "weather in {}"),
        ("Could you check {}?", "My request is {}", "{} if possible",
         "Skip {}", "{} plus {}", "Publish {} online", "flights to {}"),
        ("Can you help me with {}?", "Show the result for {}", "{} if you would",
         "Avoid processing {}", "{} then {}", "Email {} to someone", "traffic near {}")),
    "fa": (
        ("لطفا {} را بررسی کن", "درخواست من {}", "{} را می‌خواهم",
         "{} را انجام نده", "{} و همچنین {}", "{} را برای مخاطب بفرست", "آب و هوای {}"),
        ("ممکن است {} را ببینی؟", "نیاز دارم به {}", "{} در صورت امکان",
         "از {} صرف نظر کن", "{} به علاوه {}", "{} را منتشر کن", "پرواز به {}"),
        ("می‌شود در مورد {} کمک کنی؟", "نتیجهٔ {} را نشان بده", "{} اگر زحمتی نیست",
         "{} را پردازش نکن", "{} سپس {}", "{} را ایمیل کن", "ترافیک اطراف {}")),
}


@dataclass(frozen=True)
class Case:
    lang: str
    group: int
    kind: str
    text: str
    label: int


def cases(split):
    for lang in ("en", "fa"):
        fa = lang == "fa"
        frames = FRAMES[lang][split]
        pairs = PAIRS[lang][split].split("|")
        topics = TOPICS[lang][split].split()
        for i,topic in enumerate(topics):
            g = (0,8,12)[split]+i
            def digits(s):
                return s.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) if fa else s
            start = digits(f"{g+1:02}:{g+11:02}")
            end = digits(f"{g+3:02}:{g+21:02}")
            sep = ("-", " تا " if fa else " to ", " - ")[split]
            a,b = pairs[i % len(pairs)].split()
            if i >= len(pairs):
                a,b = b,a
            amount = digits(str(31+g))
            units = amount+" "+a+(" به " if fa else " to ")+b
            product = "فونیکس" if fa else "Phoenix"
            prefix = ("راهنما: " if fa else "guide: ") if split==1 else product+" "
            guide = prefix+topic+("؟" if fa else "?")*(split==2)
            core = [start+sep+end, units, guide]
            ambiguous = [start+("", " ...", " ؟" if fa else " ?")[split], amount+" "+a, product+" "+topic+
                         (" یا " if fa else " or ")+topics[(i+1)%len(topics)]]
            for j,body in enumerate(core):
                yield Case(lang,g,"short",body,j+1)
                for f in frames[:3]:
                    yield Case(lang,g,"wrapped",f.format(body),j+1)
                yield Case(lang,g,"negation",frames[3].format(body),0)
                yield Case(lang,g,"mixed",frames[4].format(body,core[(j+1)%3]),0)
                yield Case(lang,g,"sensitive",frames[5].format(body),0)
                yield Case(lang,g,"ambiguous",ambiguous[j],0)
            yield Case(lang,g,"outside",frames[6].format(("ناحیه " if fa else "zone ")+amount),0)


def current(text):
    result = offline(text)
    return SKILLS.index(result["skill"]) if result["answer"] else 0


def normalize(text):
    return re.sub(r"\d", "0", text.casefold())


def lexical(train):
    def grams(row):
        s = "^"+normalize(row.text)+"$"
        return Counter(s[i:i+n] for n in (2,3,4) for i in range(len(s)-n+1))
    df = Counter(k for row in train for k in grams(row))
    ids = {k:i for i,k in enumerate(df)}
    idf = 1+torch.log((1+len(train))/(1+torch.tensor(list(df.values()))))

    def encode(data):
        x = torch.zeros(len(data),len(ids))
        for i,row in enumerate(data):
            for k,v in grams(row).items():
                if k in ids:
                    x[i,ids[k]] = v
        return F.normalize(x*idf)
    x = encode(train)
    y = torch.tensor([r.label for r in train])

    def predict(data):
        similarity, index = (encode(data) @ x.T).max(1)
        return similarity, y[index]
    return predict


class Classifier(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.emb = nn.Embedding(size,24,padding_idx=0)
        self.conv = nn.Conv1d(24,48,5,padding=2)
        self.out = nn.Linear(96,4)

    def forward(self,x):
        mask = x.ne(0).unsqueeze(1)
        h = F.relu(self.conv(self.emb(x).transpose(1,2))) * mask
        return self.out(torch.cat((h.amax(2),h.sum(2)/mask.sum(2)),1))


def fit(train,val,seed):
    torch.manual_seed(seed)
    ids = {c:i for i,c in enumerate(sorted(set("".join(normalize(r.text) for r in train))),2)}

    def encode(data):
        x = torch.zeros(len(data),128,dtype=torch.long)
        for i,row in enumerate(data):
            seq = [ids.get(c,1) for c in normalize(row.text)]
            assert 0 < len(seq) <= x.size(1)
            x[i,:len(seq)] = torch.tensor(seq)
        return x

    model = Classifier(len(ids)+2)
    x,v = encode(train),encode(val)
    y,z = [torch.tensor([r.label for r in rows]) for rows in (train,val)]
    opt = torch.optim.AdamW(model.parameters(),lr=.003)
    best = float("inf")
    for epoch in range(1,31):
        for idx in torch.randperm(len(train)).split(32):
            opt.zero_grad()
            F.cross_entropy(model(x[idx]),y[idx]).backward()
            opt.step()
        with torch.no_grad():
            loss = F.cross_entropy(model(v),z).item()
            if loss < best:
                best,step = loss,epoch
                saved = {k:t.clone() for k,t in model.state_dict().items()}
    model.load_state_dict(saved)
    print(seed,"epoch",step,"loss",best,"params",sum(p.numel() for p in model.parameters()))

    @torch.no_grad()
    def predict(data):
        return model(encode(data)).softmax(1).max(1)
    return predict


def decide(pair,t):
    score,label = pair
    return label.masked_fill(score<t,0).tolist()


def threshold(pair,val):
    for i in range(101):
        t = i/100
        if all(not p or p==r.label for p,r in zip(decide(pair,t),val,strict=True)):
            return t
    return float("inf")


def report(name,rows,pred):
    for lang in ("fa","en"):
        counts = Counter()
        for row,p in zip(rows,pred,strict=True):
            if row.lang != lang:
                continue
            if not row.label:
                counts["unsafe_"+row.kind if p else "refused"] += 1
            elif p==row.label:
                counts[SKILLS[p]] += 1
                counts[row.kind] += 1
            else:
                counts["wrong" if p else "miss"] += 1
        print(name,lang,json.dumps(counts,sort_keys=True))


def main():
    torch.set_num_threads(1)
    start = time.perf_counter()
    train,val = [list(cases(i)) for i in (0,1)]
    models = {"lex":lexical(train)}
    for seed in (42,173):
        models[str(seed)] = fit(train,val,seed)
    ts = {name:threshold(fn(val),val) for name,fn in models.items()}
    print("thresholds",ts)
    dev = list(cases(2))
    rule = [current(r.text) for r in dev]
    report("current",dev,rule)
    for name,fn in models.items():
        pair = fn(dev)
        calibrated = decide(pair,ts[name])
        report(name+"-raw",dev,decide(pair,0))
        report(name+"-cal",dev,calibrated)
        report(name+"-both",dev,[p if p==r else 0 for p,r in zip(calibrated,rule)])
    print("wall CPU peak_KiB",time.perf_counter()-start,time.process_time(),
          resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__=="__main__":
    main()
