"""Lossless UTF-8 bytes and deterministic, scratch-trained byte BPE."""
from collections import Counter
import re


class ByteTokenizer:
    BOS = 256
    EOS = 257
    VOCAB_SIZE = 258

    def encode(self, text: str, *, boundaries: bool = True) -> list[int]:
        ids = list(text.encode("utf-8", errors="strict"))
        return [self.BOS, *ids, self.EOS] if boundaries else ids

    def decode(self, ids: list[int], *, errors: str = "replace") -> str:
        data = bytearray()
        for token in ids:
            if type(token) is not int or not 0 <= token < self.VOCAB_SIZE:
                raise ValueError("Invalid token ID")
            if token < 256:
                data.append(token)
        return data.decode("utf-8", errors=errors)


def _merge(piece: tuple[int, ...], pair: tuple[int, int], token: int) -> tuple[int, ...]:
    result = []
    i = 0
    while i < len(piece):
        if i + 1 < len(piece) and (piece[i], piece[i + 1]) == pair:
            result.append(token)
            i += 2
        else:
            result.append(piece[i])
            i += 1
    return tuple(result)


def _pieces(text: str):
    # Preserve every whitespace/non-whitespace run, with no case folding or
    # Unicode normalization. Code indentation and Persian ZWNJ round-trip.
    for match in re.finditer(r"\s+|[^\s]+", text):
        run = match.group()
        for start in range(0, len(run), 256):
            yield run[start:start + 256]


class ByteBPETokenizer(ByteTokenizer):
    """Small research BPE trainer: no pretrained vocab or external libraries.

    Training fits only a bounded prefix of the operator's training corpus.
    Validation data must not be used to learn merges.
    """
    FORMAT = "utf8-byte-bpe-v1"
    MAX_TRAIN_BYTES = 128 * 1024
    MAX_MERGES = 512

    def __init__(self, merges):
        if not isinstance(merges, (list, tuple)) or len(merges) > self.MAX_MERGES:
            raise ValueError("Invalid merge table")
        self.merges = []
        self._ranks = {}
        self._bytes = {i: bytes([i]) for i in range(256)}
        for i, pair in enumerate(merges):
            token = ByteTokenizer.VOCAB_SIZE + i
            if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                    or any(type(x) is not int or x not in self._bytes for x in pair)):
                raise ValueError("BPE merge references an invalid or future token")
            pair = tuple(pair)
            if pair in self._ranks:
                raise ValueError("Duplicate BPE merge")
            expanded = self._bytes[pair[0]] + self._bytes[pair[1]]
            if len(expanded) > 1024:
                raise ValueError("BPE token exceeds expansion limit")
            self._bytes[token] = expanded
            self._ranks[pair] = token
            self.merges.append(pair)
        self.merges = tuple(self.merges)
        self.VOCAB_SIZE = ByteTokenizer.VOCAB_SIZE + len(self.merges)

    @classmethod
    def train(cls, text: str, *, target_vocab_size: int = 512, digit_policy="default"):
        if (type(target_vocab_size) is not int
                or not ByteTokenizer.VOCAB_SIZE <= target_vocab_size <= ByteTokenizer.VOCAB_SIZE + cls.MAX_MERGES):
            raise ValueError("Unsupported research vocabulary size")
        prefix = text.encode("utf-8", errors="strict")[:cls.MAX_TRAIN_BYTES].decode("utf-8", errors="ignore")
        if not prefix:
            raise ValueError("Nonempty training text required")
        words = Counter(tuple(piece.encode("utf-8")) for piece in _pieces(prefix))
        merges: list[tuple[int, int]] = []
        expansions = {i: 1 for i in range(256)}
        if digit_policy not in ("default", "digits-v1"):
            raise ValueError("Unknown digit policy")
        protected = set()
        if digit_policy == "digits-v1":
            # Ordinary BPE pairs keep legacy encoders and serialized tables usable.
            protected.update(b"0123456789")
            for digit in "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩":
                token = ByteTokenizer.VOCAB_SIZE + len(merges)
                if token >= target_vocab_size:
                    raise ValueError("Insufficient vocabulary for digit pairs")
                pair = tuple(digit.encode())
                merges.append(pair)
                protected.add(token)
                expansions[token] = 2
                words = Counter({_merge(word, pair, token): n for word, n in words.items()})
        for token in range(ByteTokenizer.VOCAB_SIZE + len(merges), target_vocab_size):
            pairs = Counter()
            for word, frequency in words.items():
                for pair in zip(word, word[1:]):
                    if pair[0] in protected or pair[1] in protected:
                        continue
                    if expansions[pair[0]] + expansions[pair[1]] <= 1024:
                        pairs[pair] += frequency
            if not pairs:
                break
            # Deterministic frequency ordering and tie-breaking.
            pair, count = min(pairs.items(), key=lambda item: (-item[1], item[0]))
            if count < 2:
                break
            merged = Counter()
            for word, frequency in words.items():
                merged[_merge(word, pair, token)] += frequency
            words = merged
            merges.append(pair)
            expansions[token] = expansions[pair[0]] + expansions[pair[1]]
        return cls(merges)

    def _encode_piece(self, piece: str) -> tuple[int, ...]:
        ids = tuple(piece.encode("utf-8", errors="strict"))
        while len(ids) > 1:
            candidates = [(self._ranks[pair], pair) for pair in zip(ids, ids[1:]) if pair in self._ranks]
            if not candidates:
                break
            token, pair = min(candidates)
            ids = _merge(ids, pair, token)
        return ids

    def encode(self, text: str, *, boundaries: bool = True) -> list[int]:
        ids = []
        # Cache only within this encode call, with an explicit size bound.
        memo = {}
        for piece in _pieces(text):
            encoded = memo.get(piece)
            if encoded is None:
                encoded = self._encode_piece(piece)
                if len(memo) < 8192 and len(piece) <= 1024:
                    memo[piece] = encoded
            ids.extend(encoded)
        return [self.BOS, *ids, self.EOS] if boundaries else ids

    def decode(self, ids: list[int], *, errors: str = "replace") -> str:
        data = bytearray()
        for token in ids:
            if type(token) is not int or not 0 <= token < self.VOCAB_SIZE:
                raise ValueError("Invalid token ID")
            if token not in (self.BOS, self.EOS):
                data.extend(self._bytes[token])
        return data.decode("utf-8", errors=errors)

    def to_dict(self) -> dict:
        return {"format": self.FORMAT, "vocab_size": self.VOCAB_SIZE,
                "merges": [list(pair) for pair in self.merges]}

    @classmethod
    def from_dict(cls, state: dict):
        if not isinstance(state, dict) or state.get("format") != cls.FORMAT:
            raise ValueError("Invalid BPE format")
        tokenizer = cls(state.get("merges"))
        if type(state.get("vocab_size")) is not int or state["vocab_size"] != tokenizer.VOCAB_SIZE:
            raise ValueError("Invalid BPE vocabulary size")
        return tokenizer
