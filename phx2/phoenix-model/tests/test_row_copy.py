import unittest
import torch
import row_copy as r


class RowStudy(unittest.TestCase):
    def test_independent_groups_and_labels(self):
        pairs, numbers, orders = set(), set(), set(sum(r.base.ORDERS, ()))
        for split,n in enumerate((2400,400,400)):
            data = list(r.generate(split))
            self.assertEqual(len(data),n)
            self.assertTrue(orders.isdisjoint(r.LAYOUT[split]))
            orders.update(r.LAYOUT[split])
            current = set()
            for row,labels in data:
                lang,kind,q,lines,answer = row
                materials,objects,status = (s.split() for s in r.LEX[lang][:3])
                self.assertEqual(r.base.parse(lines)[r.rule(row,True)],answer)
                self.assertEqual(answer is None,kind in r.base.KINDS[2:])
                for line,number,label in zip(lines,r.base.parse(lines),labels):
                    words = set(line.split())
                    pair = frozenset((set(materials)|set(objects)) & words)
                    self.assertEqual(len(pair),2)
                    current.add((lang,pair))
                    self.assertGreater(int(number),69999)
                    self.assertNotIn(int(number),numbers)
                    numbers.add(int(number))
                    self.assertEqual(label,(pair.issubset(q.split()),status[0] in words))
            self.assertEqual(len(current),(120,40,40)[split])
            self.assertTrue(current.isdisjoint(pairs))
            pairs.update(current)

    def test_threshold(self):
        p = torch.tensor([[.65,.1,.1,.1,.05],[.91,.03,.02,.02,.02]])
        t = r.calibrate(p,torch.tensor([4,0]),torch.tensor([True,False]))
        self.assertEqual(t,.7)
        self.assertEqual(r.decide(p,t).tolist(),[4,0])
