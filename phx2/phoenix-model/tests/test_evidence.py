from collections import Counter
from types import SimpleNamespace
import unittest

import torch
from evidence import groups, lexical, winner, scores, passes
from phoenix_model import ByteTokenizer


class Evidence(unittest.TestCase):
    def test_balance(self):
        rows = list(groups())
        self.assertEqual(Counter(l for l,*_ in rows), {"fa":14,"en":14})
        self.assertEqual(len({q for *_,qs in rows for q in qs}),84)
        for _,_,choices,qs in rows:
            self.assertEqual(len(set(choices)),3)
            self.assertEqual(len(qs),3)
        self.assertEqual(lexical(("red","blue","unknown"),"red?"),0)
        self.assertEqual(lexical(("red","blue","unknown"),"green?"),2)
        self.assertEqual(winner(torch.zeros(3)),-1)
        self.assertFalse(passes(Counter(hit=27, pair=14, agreement=42, missing=12, conflict=2)))

    def test_inverse_permutations_and_bias(self):
        tok = ByteTokenizer()
        class Probe:
            config = SimpleNamespace(context=384)

            def __call__(self,x):
                logits = torch.zeros((*x.shape,258))
                for i,row in enumerate(x):
                    text = tok.decode(row.tolist())
                    label = text[text.index(") target")-1]
                    logits[i,:,ord(label)] += 3
                    logits[i,:,ord("A")] += 6
                    logits[i,:,ord("1")] += 6
                return logits,None

        for i in range(3):
            options = ["aaa","bbb","ccc"]
            options[i] = "target"
            result = scores(Probe(),tok,"en",options,"Which?")
            self.assertEqual(result.shape,(2,6,3))
            self.assertEqual(winner(result.mean((0,1))),i)
            self.assertEqual(winner((result-result).mean((0,1))),-1)
