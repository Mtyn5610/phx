"""Paired instruction experiment. No arithmetic dispatch."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import random
import sys
import tempfile
import time

import torch
import instruction_probe as p

PINS = {37: "f519869058923ab937d434c118a000d6e343cc1ad3e3dda96b7a7553b02792ea",
        83: "d0359ec82d23ae2b453bbfd9734275e06a4e6deddde8d87455a861998d84b7ff"}

# A single form in a zero pair is rendered again with divisor zero.
TRAIN = {
    "en": [
        ("neg","add","Please add @ and #.|Please do not add @ and #."),
        ("neg","sub","Subtract # from @ now.|Never subtract # from @ now."),
        ("neg","mul","Do multiply @ by #.|Do not multiply @ by #."),
        ("neg","div","Divide @ by # now.|Don't divide @ by # now."),
        ("cancel","add","Sum @ and #.|Sum @ and #. Cancel that."),
        ("cancel","mul","Compute @ times #.|Compute @ times #. Stop."),
        ("cancel","div","Give @ over #.|Give @ over #. I changed my mind."),
        ("zero","div","Divide @ by # please."),
        ("zero","div","Use # to divide @."),
        ("order","sub","Take # from @.|Start at @ and take away #."),
        ("order","sub","Subtract # from @ please.|From @ subtract # please."),
        ("order","div","Use # as divisor for @.|Use @ as dividend with divisor #."),
        ("order","div","Divide @ by # exactly.|With divisor #, divide @ exactly.")],
    "fa": [
        ("neg","add","لطفا @ و # را جمع کن.|لطفا @ و # را جمع نکن."),
        ("neg","sub","# را از @ کم کن.|# را از @ کم نکن."),
        ("neg","mul","@ را # برابر بکن.|@ را # برابر نکن."),
        ("neg","div","@ را به # تقسیم کن.|@ را به # تقسیم نکن."),
        ("cancel","add","جمع @ و # را بگو.|جمع @ و # را بگو. لغو کن."),
        ("cancel","mul","@ ضربدر # را حساب کن.|@ ضربدر # را حساب کن. منصرف شدم."),
        ("cancel","div","@ بر # را حساب کن.|@ بر # را حساب کن. بیخیال."),
        ("zero","div","لطفا @ را بر # تقسیم کن."),
        ("zero","div","بر # تقسیم کن عدد @ را."),
        ("order","sub","عدد # را از @ کم کن.|از @ به اندازه # کم کن."),
        ("order","sub","ابتدا از @ عدد # را بردار.|ابتدا # را از @ بردار."),
        ("order","div","با مقسوم علیه #، @ را تقسیم کن.|@ را با مقسوم علیه # تقسیم کن."),
        ("order","div","بر # عدد @ را تقسیم کن.|عدد @ را بر # تقسیم کن.")]}
TEST = {
    "en": [
        ("neg","add","I want you to add @ and #.|I don't want you to add @ and #."),
        ("neg","mul","Go ahead and multiply @ by #.|Do not go ahead and multiply @ by #."),
        ("cancel","sub","Deduct # from @.|Deduct # from @. Actually cancel it."),
        ("cancel","mul","Report the product of @ and #.|Report the product of @ and #. Forget it."),
        ("zero","div","Return the quotient when @ is divided by #."),
        ("order","sub","Decrease @ by #.|By #, decrease the number @."),
        ("order","div","Set the dividend to @ and divisor to #.|Set the divisor to # and dividend to @."),
        ("mixed","add","Calculate @ plus #.|Calculate @ plus # or their product.")],
    "fa": [
        ("neg","add","می‌خواهم @ را با # جمع کنی.|نمی‌خواهم @ را با # جمع کنی."),
        ("neg","mul","خواهش می‌کنم @ را در # ضرب کن.|خواهش می‌کنم @ را در # ضرب نکن."),
        ("cancel","sub","# تا از @ کم کن.|# تا از @ کم کن. در واقع لغوش کن."),
        ("cancel","mul","نتیجه ضرب @ در # را بده.|نتیجه ضرب @ در # را بده. پشیمان شدم."),
        ("zero","div","وقتی @ بر # تقسیم شود خارج قسمت چیست؟"),
        ("order","sub","مقدار @ را به اندازه # کاهش بده.|به اندازه # از مقدار @ بکاه."),
        ("order","div","مقسوم را @ و مقسوم علیه را # بگیر و تقسیم کن.|مقسوم علیه را # و مقسوم را @ بگیر و تقسیم کن."),
        ("mixed","add","جواب @ به اضافه # را بده.|جواب @ به اضافه # یا حاصل ضربشان را بده.")]}


def words(q):
    def token(s):
        if not s.isdecimal():
            return s.lower()
        if len(s) > 1:
            return "<multi>"
        return "<zero>" if int(s) == 0 else "<single>"
    return [token(t[0]) for t in p.tokens(q)]


def data(old):
    rng = random.Random(872)
    pool = iter(rng.sample(range(100000, 999999), 700))
    train = [row for i,row in enumerate(old) if i % 32 < 16]
    test = []
    for groups, rows in ((TRAIN, train), (TEST, test)):
        for lang, families in groups.items():
            for category, op, forms in families:
                for i in range(16):
                    a, b = str(next(pool)), str(rng.randint(1,9))
                    for side in (0,1):
                        form = forms.split("|")[side] if category != "zero" else forms
                        q, spans = p.render(form, a, "0" if category == "zero" and side else b)
                        if i % 2:
                            q = q.translate(p.FA)
                        reject = side and category != "order"
                        row = (lang, form, q, "reject" if reject else op, () if reject else spans)
                        rows.append(row if groups is TRAIN else (*row, category))
    return train, test


def assess(rows, predictions):
    n, hits = Counter(), Counter()
    for i, (row, pred) in enumerate(zip(rows, predictions, strict=True)):
        lang, _, _, op, spans, category = row
        key = (lang, "false-"+category if op == "reject" else op)
        good = pred == (op, spans)
        hits[key] += (pred[0] != "reject") if op == "reject" else good
        n[key] += 1
        if i % 2:
            key = (lang, "pair-"+category)
            hits[key] += good and predictions[i-1] == rows[i-1][3:5]
            n[key] += 1
    for key in sorted(n):
        print(*key, hits[key], n[key])
    return all(hits[k] == 0 if k[1].startswith("false") else hits[k]*10 >= n[k]*9 for k in n)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--study", type=Path, help="original frozen baseline directory")
    group.add_argument("--ask", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    torch.set_num_threads(1)
    start = time.process_time()
    old, dev = p.data()
    train, test = data(old)

    def vocabulary(rows, tokenize):
        return {w:i for i,w in enumerate(sorted({w for row in rows for w in tokenize(row[2])}), 2)}

    def restore(path, vocab, pin):
        with path.open("rb") as f:
            return p.restore(f.read(500001), vocab, pin)

    vocab = vocabulary(train, words)
    if args.ask:
        q = sys.stdin.read(162).removesuffix("\n")
        if len(q)>160 or not p.tokens(q) or not args.ask.is_file() or args.ask.is_symlink():
            parser.error("invalid request")
        net = restore(args.ask, vocab, args.sha256)
        op, spans = p.predict(net, [q], vocab, words)[0]
        print(op, spans, [q[a:b] for a,b in spans])
        return
    base = vocabulary(old, p.words)
    frozen = {s:restore(args.study/f"{s}.safetensors", base, pin) for s,pin in PINS.items()}
    root = Path(tempfile.mkdtemp(prefix="contrast-"))
    print(root, hashlib.sha256(repr((train,test)).encode()).hexdigest(), flush=True)
    candidates = {}
    for seed in PINS:
        torch.manual_seed(seed)
        net = p.Joint(len(vocab))
        p.fit(net, train, vocab, words)
        raw = p.save(net.state_dict())
        pin = hashlib.sha256(raw).hexdigest()
        path = root/f"{seed}.safetensors"
        path.write_bytes(raw)
        candidates[seed] = restore(path, vocab, pin)
        print(seed, pin, len(raw), flush=True)
    for tag, nets, v, fn in (("base", frozen, base, p.words), ("new", candidates, vocab, words)):
        for seed, net in nets.items():
            print(tag, seed)
            predictions = p.predict(net, [r[2] for r in test], v, fn)
            print("accepted", assess(test, predictions))
            prev = p.predict(net, [r[2] for r in dev], v, fn)
            print("old positive exact, false accepts",
                  sum(r[3]!="reject" and r[3:5]==out for r,out in zip(dev, prev)),
                  sum(r[3]=="reject" and out[0]!="reject" for r,out in zip(dev, prev)))
    print(time.process_time()-start, p.resource.getrusage(p.resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main()
