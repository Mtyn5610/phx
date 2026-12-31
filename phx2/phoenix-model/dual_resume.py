"""Single-threaded CPU research trainer. Keep the printed pin separately."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

import torch
from safetensors.torch import load, save
import dual_column as d

MAX = 256 * 1024
KEYS = ("step", "exp_avg", "exp_avg_sq")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def publish(path, raw):
    # Same-filesystem create-if-absent. No fallback to overwrite.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.link(tmp, path)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)


def metadata(data, seed, opt):
    config = dict(seed=seed, torch=str(torch.__version__), threads=1,
                  adam=opt.defaults, batch=192, width=4, rows=24576,
                  sources=[digest(Path(m.__file__).read_bytes())
                           for m in (d, d.old)] + [digest(Path(__file__).read_bytes())])
    return json.dumps(dict(version="dual-cpu-1", config=config,
                           dataset=digest(repr(data).encode())),
                      sort_keys=True, separators=(',', ':')).encode() + b'\n'


def tensors(net, opt, empty=False):
    result = {"rng": torch.get_rng_state()}
    for name, p in net.named_parameters():
        result[name] = p.detach()
        for key in KEYS:
            result[name+'/'+key] = ((torch.zeros(()) if key == "step" else torch.zeros_like(p))
                                    if empty else opt.state[p][key])
    return result


def check(values, step):
    for name, v in values.items():
        if (not torch.isfinite(v).all() or
                (name.endswith('/step') and v.item() != step) or
                (name.endswith('/exp_avg_sq') and (v < 0).any())):
            raise ValueError("invalid training state")


def restore(raw, pin, meta, net, opt, stop):
    if len(raw) > MAX or digest(raw) != pin or not raw.startswith(meta):
        raise ValueError("checkpoint identity mismatch")
    step = int.from_bytes(raw[len(meta):len(meta)+4], "little")
    body = raw[len(meta)+4:]
    schema = save(tensors(net, opt, empty=True))
    end = 8 + int.from_bytes(schema[:8], "little")
    if not 0 < step < stop or len(body) != len(schema) or body[:end] != schema[:end]:
        raise ValueError("invalid step or tensor layout")
    values = load(body)
    check(values, step)
    # Replay just the bounded sampler, never install arbitrary RNG bytes.
    for _ in range(step):
        torch.randint(24576, (192,))
    if not torch.equal(torch.get_rng_state(), values["rng"]):
        raise ValueError("inconsistent sampler")
    with torch.no_grad():
        for name, p in net.named_parameters():
            p.copy_(values[name])
            opt.state[p] = {k: values[name+'/'+k] for k in KEYS}
    return step


def run(data, seed, stop, raw=None, pin=None):
    if (not 1 <= stop <= 2400 or seed not in (37, 83) or
            torch.get_num_threads() != 1 or len(data[0]) != 12288):
        raise ValueError("unsupported configuration")
    torch.manual_seed(seed)
    net = d.Dual()
    opt = torch.optim.Adam(net.parameters(), lr=.004)
    meta = metadata(data, seed, opt)
    start = 0 if raw is None else restore(raw, pin, meta, net, opt, stop)
    d.fit(net, data[0], optimizer=opt, steps=stop-start)
    values = tensors(net, opt)
    check(values, stop)
    return meta + stop.to_bytes(4, "little") + save(values)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=int, choices=(37, 83), required=True)
    parser.add_argument('--stop', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--resume', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--export', type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if (args.resume is None) != (args.sha256 is None):
        parser.error("resume requires separate SHA256")
    raw = None
    if args.resume:
        if args.resume.is_symlink() or not args.resume.is_file():
            parser.error("expected local checkpoint")
        with args.resume.open('rb') as f:
            raw = f.read(MAX+1)
    data = d.dataset()
    try:
        result = run(data, args.seed, args.stop, raw, args.sha256)
        publish(args.out, result)
    except (ValueError, OSError):
        parser.error("invalid run or checkpoint publication failed")
    print("checkpoint", digest(result), flush=True)
    if args.export:
        values = load(result.split(b'\n', 1)[1][4:])
        net = d.Dual().eval()
        net.load_state_dict({k: values[k] for k in net.state_dict()})
        weights = save(net.state_dict())
        publish(args.export, weights)
        print("inference", digest(weights))
        for op in (0, 1):
            scores = [d.score(net, op, w, pairs)[0][0]
                      for (o, w, _), pairs in data[1].items() if o == op]
            print("operation", op, sum(scores), "/ 768")


if __name__ == "__main__":
    main()
