"""Single-file CPU inference for the two frozen research runs only."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

PINS = {
    "d651628374afa099d14e8c3aed212b3b1a217d73575d10348152c0e92a7bc9fa",
    "0515f24a3180601291bfd2ce1b7b801e5dc53ffb259ced15a028d6c7ace2dec7",
}
SIZE = 66540
SCHEMA = {}
offset = 0
for layer, inputs, outputs in (("cell.0",23,128), ("cell.2",128,96), ("out",96,11)):
    for name, shape in (("bias",[outputs]), ("weight",[outputs,inputs])):
        end = offset + math.prod(shape)*4
        SCHEMA[layer+"."+name] = dict(dtype="F32",shape=shape,data_offsets=[offset,end])
        offset = end
HEADER = struct.pack("<Q",440) + json.dumps(SCHEMA,separators=(",",":")).encode().ljust(440)
FORMS = (("Add {} and {}.", "What is {} plus {}?", "جمع {} و {} چند است؟", "{} و {} را جمع کن."),
         ("What is {} minus {}?", "Subtract the second from the first: {}, {}.",
          "{} منهای {} چند است؟", "از {} عدد {} را کم کن."))


def parse(text):
    if len(text)<=100 and text.isprintable():
        q = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹","0123456789"))
        for op,forms in enumerate(FORMS):
            for form in forms:
                m = re.fullmatch(re.escape(form).replace(r"\{\}",r"(0|[1-9][0-9]{0,9})"),q)
                if m:
                    a,b = m.groups()
                    if not op or (len(a),a)>=(len(b),b):
                        return op,a,b
    raise ValueError("unsupported request")


def decode(raw):
    # Byte-exact schema also rejects duplicate keys and ambiguous offsets.
    if len(raw)!=SIZE or not raw.startswith(HEADER):
        raise ValueError("unexpected layout")
    tensors = {}
    for key,spec in SCHEMA.items():
        start,end = spec["data_offsets"]
        width = spec["shape"][-1]
        rows = list(struct.iter_unpack(f"<{width}f",raw[len(HEADER)+start:len(HEADER)+end]))
        if not all(math.isfinite(x) for row in rows for x in row):
            raise ValueError("invalid parameter")
        tensors[key] = rows[0] if len(spec["shape"])==1 else rows
    return tensors


def verify(raw):
    if hashlib.sha256(raw).hexdigest() not in PINS:
        raise ValueError("unrecognized weights")
    return decode(raw)


def predict(tensors,request):
    def linear(layer,x):
        return [b+sum(map(float.__mul__,row,x)) for b,row in
                zip(tensors[layer+".bias"],tensors[layer+".weight"])]

    op,a,b = request
    width = max(len(a),len(b))+1
    state = 0.0
    digits = []
    for left,right in zip(a.zfill(width)[::-1],b.zfill(width)[::-1]):
        x = [0.0]*23
        x[int(left)] = x[10+int(right)] = x[20+op] = 1.0
        x[-1] = state
        for layer in ("cell.0","cell.2"):
            x = [max(0.0,v) for v in linear(layer,x)]
        logits = linear("out",x)
        state = 1.0/(1.0+math.exp(-logits[10]))
        digits.append(str(max(range(10),key=logits.__getitem__)))
    return "".join(reversed(digits))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ask",type=Path,required=True)
    path = parser.parse_args().ask
    try:
        request = parse(sys.stdin.readline(102).removesuffix("\n") if sys.stdin.isatty()
                        else sys.stdin.read(102).removesuffix("\n"))
    except ValueError:
        parser.error("Unsupported request")
    try:
        if str(path).startswith(("//","\\\\")) or path.is_symlink() or not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            net = verify(stream.read(SIZE+1))
    except (ValueError,OSError):
        parser.error("Missing or untrusted frozen checkpoint")
    raw = predict(net,request)
    print(json.dumps(dict(experimental=True,raw=raw,answer=raw.lstrip("0") or "0")))
