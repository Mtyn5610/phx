from collections import Counter
from hashlib import sha256
from itertools import combinations
import unittest

from reading_study import ROOT, development, canonical, grade, duration_control
from notebooks import documents, key
import prepare_mini
import prepare_v4


def grams(text,n):
    words = key(text).split()
    return {tuple(words[i:i+n]) for i in range(len(words)-n+1)}


class Reading(unittest.TestCase):
    def test_frozen_groups(self):
        raw = (ROOT/"final.lock").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         "134983f22b0bb2e54d21d36a457d4fd17b9e8eeee430668fcddc972a4968c8d3")
        groups = {}
        seen = set()
        sources = [text for _,_,text in documents()]
        sources.extend(turns[0] for split,_,_,turns in (*prepare_mini.rows(),*prepare_mini.expanded_rows())
                       if split=="train")
        sources.extend(prepare_v4.problem(domain,k,i,fa)[0] for domain in prepare_v4.DOMAINS
                       for k in range(4) for i in range(80) for fa in (True,False))
        known = set().union(*(grams(d,5) for d in sources))
        for count, rows in [(2,list(development())),(1,[s.split("|") for s in raw.decode().splitlines()])]:
            tally = Counter()
            for lang,skill,name,q,a,ka,b,kb in rows:
                tally[lang,skill] += 1
                self.assertNotIn(name,groups)
                self.assertTrue(all((q,a,b,ka,kb)))
                self.assertEqual((ka,kb).count("?"),int(skill=="unknown"))
                self.assertTrue(set(map(canonical,ka.split(";"))).isdisjoint(map(canonical,kb.split(";"))))
                groups[name]=[]
                for story in (a,b):
                    self.assertNotIn(key(story),seen)
                    seen.add(key(story))
                    self.assertFalse(grams(story,5)&known)
                    groups[name].append(grams(story+" "+q,2))
            self.assertEqual(len(tally),14)
            self.assertEqual(set(tally.values()),{count})
        for left,right in combinations(groups.values(),2):
            for x in left:
                for y in right:
                    self.assertLess(len(x&y)/len(x|y),.6)

    def test_exported_abstention_is_explicit_and_complete(self):
        from evidence_data import ABSTAIN
        for lang, text in ABSTAIN.items():
            reply = dict(answer=text, status="complete")
            self.assertTrue(grade(lang, "?", reply)["abstain"])
            self.assertTrue(grade(lang, "7", reply)["false_refusal"])
            for status in ("incomplete", "invalid"):
                self.assertFalse(grade(lang, "?", dict(reply, status=status))["abstain"])

    def test_scoring(self):
        def mark(key,text):
            return grade("en",key,dict(answer=text,status="complete" if text else "invalid"))
        self.assertEqual(mark("6;six","Six.")["semantic"],1)
        self.assertEqual(mark("6;six","Six.")["exact"],0)
        self.assertEqual(mark("6;six","not six")["semantic"],0)
        self.assertEqual(mark("?",None)["abstain"],0)
        self.assertEqual(mark("?","unknown")["abstain"],1)
        self.assertEqual(duration_control(),dict(fa=2,en=2))
