"""Bundle a trusted, locally trained default Mini for private Windows use."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from .mini_chat import load_mini
from .pack import pack


def bundle(run, destination):
    model, tok = load_mini(run)
    if model.config.width != 128 or tok.VOCAB_SIZE != 512 or len(tok.merges) != 254:
        raise ValueError("Requires Mini with 512-token BPE")
    with TemporaryDirectory() as tmp:
        weights = Path(tmp)/"model.phm"
        pack(model, weights)
        data = b"PMB1" + b"".join(struct.pack("<HH", *pair) for pair in tok.merges) + weights.read_bytes()
    with destination.open("xb") as stream:
        stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trusted-run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(bundle(args.trusted_run, args.output))
