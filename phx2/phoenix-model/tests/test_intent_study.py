import unittest
import intent_study as s


class IntentStudy(unittest.TestCase):
    def test_groups(self):
        seen, groups, lex, masked = set(), set(), set(), set()
        for split,n in enumerate((400,200,200)):
            rows = list(s.cases(split))
            self.assertEqual(len(rows),n)
            patterns = {s.normalize(r.text) for r in rows}
            self.assertTrue(masked.isdisjoint(patterns), masked & patterns)
            masked.update(patterns)
            group = {r.group for r in rows}
            self.assertTrue(groups.isdisjoint(group))
            groups.update(group)
            words = set()
            for lang in s.TOPICS:
                words.update(s.TOPICS[lang][split].split())
                words.update(s.PAIRS[lang][split].replace("|"," ").split())
                words.update(s.FRAMES[lang][split])
            self.assertTrue(lex.isdisjoint(words))
            lex.update(words)
            for r in rows:
                self.assertNotIn(r.text,seen)
                seen.add(r.text)
                if r.kind=="short":
                    self.assertEqual(s.current(r.text),r.label,r.text)
                if r.kind=="ambiguous":
                    self.assertEqual(s.current(r.text),0,r.text)

    def test_reject_wrong(self):
        pair = (s.torch.tensor([.6,.8]),s.torch.tensor([1,2]))
        rows = [s.Case("fa",0,"negation","",0),s.Case("en",1,"short","",2)]
        self.assertEqual(s.decide(pair,s.threshold(pair,rows)),[0,2])
