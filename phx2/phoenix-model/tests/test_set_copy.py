import unittest
import torch
import set_copy as s


class CopyStudy(unittest.TestCase):
    def test_splits_and_oracle(self):
        seen, pairs = set(), set()
        for split, n in enumerate((1920,320,320)):
            data = list(s.rows(split))
            self.assertEqual(len(data), n)
            current = set()
            for lang,kind,q,lines,gold in data:
                self.assertEqual(gold is None, kind in s.KINDS[2:])
                self.assertEqual(s.parse(lines)[s.rule(lang,q,lines,True)], gold)
                colors, shapes = [set(words.split()) for words in s.WORDS[lang][:2]]
                for line,value in zip(lines,s.parse(lines)):
                    self.assertNotIn(int(value),seen)
                    seen.add(int(value))
                    current.add((lang, *sorted(set(line.split()) & (colors|shapes))))
            self.assertTrue(current.isdisjoint(pairs))
            self.assertEqual(len(current), (64,32,32)[split])
            pairs.update(current)

    def test_order(self):
        net = s.SetCopy().eval()
        x = torch.randint(1,60,(3,23))
        m = torch.randint(0,2,x.shape)
        order = [2,0,3,1]
        def reorder(a):
            return torch.cat([a[:,:3],a[:,3:].reshape(-1,4,5)[:,order].flatten(1)],1)
        torch.testing.assert_close(net(reorder(x),reorder(m)),net(x,m)[:,order+[4]])
