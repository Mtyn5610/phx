"""Joint offline instruction probe. Never dispatch a prediction."""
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
from safetensors.torch import load, save
import four_portable

OPS = ("reject", "add", "sub", "mul", "div")
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
# @ and # mark semantic argument order, irrespective of surface order.
TRAIN = {
    "en": (
        "Do not add @ and #.|Never subtract # from @.|Multiply -@ by #.|Divide @ by # and add 3.|Is @ larger than #?|Add @ or divide by #.|Round @ to # places.|Cancel the product of @ and #.|Divide @ by # please, no, stop.|Add @, # and 6.",
        "Add @ and #.|Find the sum of @ and #.|What is @ plus #?|Increase @ by #.",
        "Subtract # from @.|What is @ minus #?|Reduce @ by #.|Take # away from @.",
        "Multiply @ by #.|What is @ times #?|Find the product of @ and #.|Scale @ by a factor of #.",
        "Divide @ by #.|What is @ over #?|Find the quotient of @ and #.|Use # as divisor and @ as dividend."),
    "fa": (
        "@ و # را جمع نکن.|از @ عدد # را کم نکن.|منفی @ ضربدر # چند است؟|@ را بر # تقسیم کن و ۳ تا اضافه کن.|@ از # بیشتر است؟|@ و # را جمع یا ضرب کن.|@ را تا # رقم گرد کن.|حاصل ضرب @ و # را نمی‌خواهم.|@ را بر # تقسیم کن، نه، صبر کن.|@ و # و ۶ را جمع کن.",
        "جمع @ و # چند است؟|@ و # را جمع کن.|@ به علاوه # چند است؟|به @ عدد # را اضافه کن.",
        "از @ عدد # را کم کن.|@ منهای # چند است؟|# را از @ بردار.|@ را به اندازه # کاهش بده.",
        "@ ضربدر # چند است؟|@ را در # ضرب کن.|حاصل ضرب @ و # چیست؟|@ را # برابر کن.",
        "@ تقسیم بر # چند است؟|@ را بر # تقسیم کن.|خارج قسمت @ بر # را بنویس.|مقسوم علیه # و مقسوم @ است، تقسیم کن.")}
TEST = {
    "en": (
        "Please skip the sum of @ and #.|I changed my mind about subtracting # from @.|Don't multiply @ by #.|Without dividing @ by #, explain division.|Add @ to # or multiply them?|Multiply @ by # then subtract 8.|What is @ plus # plus 2?|Give me @ divided by #.|Subtract @ from #.|Divide @ by -#.|Can you compare @ with #?|What is the weather at @ and #?",
        "How much do @ and # total?|Start at @ and add #.|Combine @ with # by addition.",
        "If I remove # from @, what remains?|Start with @ and subtract #.|By how much does @ exceed #?",
        "Compute @ multiplied by #.|How much is @ taken # times?|Give me @ lots of #.",
        "How many groups of # fit in @, with remainder?|Split @ equally among # people and give the remainder.|With # as the divisor, divide @."),
    "fa": (
        "از جمع @ با # صرف نظر کن.|دیگر نمی‌خواهم # را از @ کم کنی.|لطفاً @ را در # ضرب نکن.|بدون تقسیم @ بر # روش را توضیح بده.|@ و # را جمع کنم یا ضرب؟|@ را در # ضرب کن و بعد ۸ تا کم کن.|مجموع @ و # و ۲ چقدر است؟|خارج قسمت @ تقسیم بر # چیست؟|از # عدد @ را کم کن.|@ را بر منفی # تقسیم کن.|@ را با # مقایسه کن.|دمای هوا در @ و # چقدر است؟",
        "مجموع @ با # چقدر می‌شود؟|اگر @ داشته باشم و # دیگر بگیرم چند دارم؟|روی @ به اندازه # بگذار.",
        "اگر # تا از @ حذف شود چند می‌ماند؟|@ دارم و # تا خرج کردم، چند مانده؟|@ چند واحد از # بیشتر است؟",
        "هر یک از @ جعبه # مهره دارد، کل مهره‌ها چند است؟|@ را در عدد # ضرب بزن.|@ دسته # تایی چند می‌شود؟",
        "چند دسته # تایی از @ درمی‌آید و چند می‌ماند؟|@ را بین # نفر مساوی پخش کن و باقی‌مانده را بگو.|با مقسوم علیه # عدد @ را تقسیم کن.")}


def render(template, a, b):
    q = template.replace("@", a).replace("#", b)
    spans = []
    for mark, value in (("@", a), ("#", b)):
        start = len(template.split(mark)[0].replace("@", a).replace("#", b))
        spans.append((start, start+len(value)))
    return q, tuple(spans)


def data():
    rng = random.Random(431)
    pool = iter(rng.sample(range(100, 100000), 3000))
    splits = []
    for templates, n in ((TRAIN, 32), (TEST, 16)):
        rows = []
        for lang, groups in templates.items():
            for op, group in zip(OPS, groups, strict=True):
                for index, form in enumerate(group.split("|")):
                    for i in range(n):
                        a = str(next(pool))
                        b = "0" if templates is TEST and op == "reject" and index == 7 else str(rng.randint(1,9))
                        q, spans = render(form, a, b)
                        if i % 2:
                            q = q.translate(FA)
                        rows.append((lang, form, q, op, spans if op != "reject" else ()))
        splits.append(rows)
    return splits


def tokens(q):
    return list(re.finditer(r"\d+|[^\W\d_]+|[^\w\s]|_", q))


def words(q):
    return ["<num>" if t[0].isdecimal() else t[0].lower() for t in tokens(q)]


def encode(qs, vocab, tokenize=words):
    return nn.utils.rnn.pad_sequence(
        [torch.tensor([vocab.get(w, 1) for w in tokenize(q)]) for q in qs], batch_first=True)


class Joint(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.emb = nn.Embedding(size+2, 32, padding_idx=0)
        self.gru = nn.GRU(32, 40, bidirectional=True, batch_first=True)
        self.op = nn.Linear(80, 5)
        self.ptr = nn.Linear(80, 2)

    def forward(self, x):
        packed = nn.utils.rnn.pack_padded_sequence(self.emb(x), (x != 0).sum(1),
                                                   batch_first=True, enforce_sorted=False)
        out, _ = self.gru(packed)
        h, _ = nn.utils.rnn.pad_packed_sequence(out, batch_first=True, total_length=x.size(1))
        masked = h.masked_fill((x == 0).unsqueeze(-1), -1e9)
        return self.op(masked.amax(1)), self.ptr(h).masked_fill((x == 0).unsqueeze(-1), -1e9)


def fit(net, rows, vocab, tokenize=words):
    x = encode([row[2] for row in rows], vocab, tokenize)
    y = torch.tensor([OPS.index(row[3]) for row in rows])
    positions = []
    for _, _, q, _, spans in rows:
        offsets = [t.span() for t in tokens(q)]
        positions.append([offsets.index(s) for s in spans] or [-100,-100])
    target = torch.tensor(positions)
    opt = torch.optim.Adam(net.parameters(), lr=.004)
    for _ in range(600):
        ix = torch.randint(len(rows), (64,))
        op, ptr = net(x[ix])
        loss = F.cross_entropy(op, y[ix]) + F.cross_entropy(ptr, target[ix])
        opt.zero_grad()
        loss.backward()
        opt.step()


def decode(q, op, indices):
    return OPS[op], tuple(tokens(q)[i].span() for i in indices) if op else ()


@torch.no_grad()
def predict(net, qs, vocab, tokenize=words):
    op, ptr = net(encode(qs, vocab, tokenize))
    return [decode(q, o, ix) for q, o, ix in
            zip(qs, op.argmax(1).tolist(), ptr.argmax(1).tolist(), strict=True)]


def baseline(q):
    try:
        op, _, _ = four_portable.parse(q)
    except ValueError:
        return "reject", ()
    return {0:"add",1:"sub","multiply":"mul","divide":"div"}[op], tuple(t.span() for t in tokens(q) if t[0].isdecimal())


def evaluate(rows, predictions):
    counts = Counter()
    for (lang, form, q, op, spans), (chosen, got) in zip(rows, predictions, strict=True):
        key = lang+"-"+op
        counts[key+"/n"] += 1
        counts[key+"/op"] += int(op == chosen)
        counts[key+"/exact"] += int((op, spans) == (chosen, got))
        if op != "reject" and chosen == "reject":
            counts[lang+"/false_refusal"] += 1
        if op != "reject" and got == spans[::-1]:
            counts[lang+"/reverse"] += 1
        if op == "reject" and chosen != op:
            counts[lang+"/false/"+str(TEST[lang][0].split("|").index(form))] += 1
    print(json.dumps(counts, sort_keys=True))


def restore(raw, vocab, pin):
    net = Joint(len(vocab))
    template = save(net.state_dict())
    end = 8 + int.from_bytes(template[:8], "little")
    if sha256(raw).hexdigest() != pin or len(raw) != len(template) or raw[:end] != template[:end]:
        raise ValueError("invalid snapshot")
    weights = load(raw)
    if not all(torch.isfinite(v).all() for v in weights.values()):
        raise ValueError("nonfinite snapshot")
    net.load_state_dict(weights)
    return net.eval()


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study", action="store_true")
    group.add_argument("--ask", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    torch.set_num_threads(1)
    start = time.process_time()
    train, test = data()
    vocab = {w:i for i,w in enumerate(sorted({w for row in train for w in words(row[2])}), 2)}
    if args.ask:
        q = sys.stdin.read(162).removesuffix("\n")
        if not tokens(q) or len(q)>160 or not args.ask.is_file() or args.ask.is_symlink():
            parser.error("invalid input")
        with args.ask.open("rb") as stream:
            net = restore(stream.read(500001), vocab, args.sha256)
        op, spans = predict(net, [q], vocab)[0]
        print(json.dumps(dict(experimental=True, op=op, spans=spans, copies=[q[a:b] for a,b in spans]), ensure_ascii=False))
        return
    root = Path(tempfile.mkdtemp(prefix="instruction-"))
    print(root, len(train), len(test), sha256(repr((train,test)).encode()).hexdigest(), flush=True)
    qs = [r[2] for r in test]
    evaluate(test, [baseline(q) for q in qs])
    for seed in (37,83):
        torch.manual_seed(seed)
        net = Joint(len(vocab))
        fit(net, train, vocab)
        path = root/f"{seed}.safetensors"
        raw = save(net.state_dict())
        pin = sha256(raw).hexdigest()
        path.write_bytes(raw)
        restored = restore(path.read_bytes(), vocab, pin)
        predictions = predict(restored, qs, vocab)
        if predictions != predict(net.eval(), qs, vocab):
            raise ValueError("reload mismatch")
        print(seed, pin, len(raw), sum(p.numel() for p in net.parameters()))
        evaluate(test, predictions)
        print(time.process_time()-start, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)


if __name__ == "__main__":
    main()
