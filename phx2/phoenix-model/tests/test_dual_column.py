import unittest
import torch
import dual_column as d


class Dual(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(d.parse("از ۱۰۰ عدد ۹ را کم کن."),(1,"100","9"))
        self.assertEqual(d.parse("What is 17 minus 17?"),(1,"17","17"))
        for q in d.BAD:
            self.assertIsNone(d.parse(q))

    def test_no_repair(self):
        model = d.Dual()
        with torch.no_grad():
            for p in model.parameters():
                p.zero_()
            model.out.bias[6] = 1
        self.assertEqual(d.predict(model,[(0,"10","1"),(1,"10","1")]),["666","666"])

    def test_split(self):
        train,test,old = d.dataset()
        rows = [tuple(sorted(p)) for p in train]
        for (op,w,k),pairs in test.items():
            self.assertEqual(len(pairs),64)
            for a,b in pairs:
                self.assertEqual(max(len(a),len(b)),w)
                self.assertEqual(d.kind(op,a,b),k)
                rows.append(tuple(sorted((a,b))))
        self.assertEqual(len(rows),len(set(rows)))
        self.assertFalse(set(rows)&{tuple(sorted(p)) for g in old.values() for p in g})
        self.assertEqual(d.flags(1,"1000","1",5),[1,1,1,0,0])
