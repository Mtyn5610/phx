"""Lossless UTF-8 byte baseline; no externally pretrained tokenizer."""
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
