import unittest
import layer_probe as p


class Layers(unittest.TestCase):
    def test_swaps(self):
        rows = list(p.swaps())
        self.assertEqual(len(rows), 64)
        for slot, lang, x, y in rows:
            self.assertEqual(len(x), len(y))
            self.assertEqual(sum(a != b for a,b in zip(x,y)), 1)
            self.assertEqual([i for i,(a,b) in enumerate(zip(
                [s for s in x if s.isdecimal()], [s for s in y if s.isdecimal()])) if a!=b],
                [[3,2,7,6][slot]])

    def test_layers(self):
        import torch
        from phoenix_model.mini import PhoenixTransformer, ModelConfig
        net = PhoenixTransformer(ModelConfig.mini()).eval()
        x = torch.tensor([[3,4,5]])
        states = p.layers(net,x)
        self.assertEqual(len(states),9)
        torch.testing.assert_close(net.head(states[-1]),net(x)[0])

    def test_fresh(self):
        used = {v for rows in p.c.groups().values() for a,b,*_ in rows for v in (a,b)}
        rows = list(p.fresh())
        self.assertEqual(len(rows),64)
        for _,q,gold in rows:
            import re
            a,b = map(int,re.findall(r"\d+",q))
            self.assertFalse({a,b} & used)
            self.assertEqual(str(a+b),gold)
