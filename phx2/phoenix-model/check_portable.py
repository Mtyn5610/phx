"""Optional offline parity check. Only the reference process imports torch."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import dual_column as d
import dual_portable as p


def check(path,groups):
    tensors = p.verify(path.read_bytes())
    net = d.Dual()
    net.load_state_dict(d.load_file(str(path)))
    net.eval()
    count = 0
    for op,pairs in groups:
        rows = [(op,a,b) for a,b in pairs]
        for i,(request,raw) in enumerate(zip(rows,d.predict(net,rows),strict=True)):
            for forms in (d.SUB if op else d.old.FORMS):
                q = forms[i%2].format(*request[1:])
                if not q.isascii():
                    q = q.translate(d.old.FA)
                if p.parse(q)!=request or d.parse(q)!=request:
                    raise ValueError("parser mismatch")
            if p.predict(tensors,request)!=raw:
                raise ValueError("output mismatch")
            count += 1
    for q in d.BAD:
        try:
            p.parse(q)
        except ValueError:
            continue
        raise ValueError("unexpected acceptance")

    def cli(file,q):
        return subprocess.run([sys.executable,"-I","-S","-B","-X","utf8",
                               str(Path(p.__file__)),"--ask",str(file)],
                              input=q.encode(),capture_output=True,timeout=10)

    for q in ("از ۱۰۰۰۰۰۰۰۰۰ عدد ۱ را کم کن.", "Add 0 and 0.", "What is 9999999999 plus 1?"):
        result = cli(path,q)
        result.check_returncode()
        ref = d.predict(net,[d.parse(q)])[0]
        if json.loads(result.stdout)!=dict(experimental=True,raw=ref,answer=d.old.display(ref)):
            raise ValueError("CLI mismatch")
    with tempfile.TemporaryDirectory() as folder:
        changed = Path(folder)/"changed"
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        changed.write_bytes(data)
        for result in (cli(changed,"Add 1 and 1."),cli(path,"What is 1 minus 2?")):
            if result.returncode!=2 or result.stdout:
                raise ValueError("expected rejection")
    print(path.name,count,"matched")


if __name__=="__main__":
    d.torch.set_num_threads(1)
    _,test,old = d.dataset()
    groups = [(op,g) for (op,w,k),g in test.items()] + [(0,g) for g in old.values()]
    groups.extend((op,[pair]) for pair in d.EDGES for op in (0,1))
    for seed in (37,83):
        check(Path(sys.argv[1])/f"{seed}.safetensors",groups)
