"""Book checkpoint primitives isolated from source-pinned arithmetic experiments."""
import hashlib
import os
from pathlib import Path
import tempfile

import torch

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
