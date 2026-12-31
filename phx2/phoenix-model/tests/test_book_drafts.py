import unittest
from unittest.mock import patch
import book_drafts as b


class Drafts(unittest.TestCase):
    def test_bounds(self):
        row = b.drafts()[0]
        for change in (dict(status="approved"), dict(span=[0,9999]), dict(split="held"),
                       dict(questions=["same","same"]), dict(answer="wrong")):
            with self.assertRaises(ValueError):
                b.check(dict(row, **change), "untrusted")

    def test_control(self):
        row = b.drafts()[0]
        text = "یک نشان"
        r = dict(row, sha256=b.digest(text), span=[3,7], answer="نشان")
        b.check(r, text)
        for change in (dict(answer="other"),dict(span=[3,8]),dict(status="accepted"),
                       dict(split="held"),dict(questions=["same","same"])):
            with self.assertRaises(ValueError):
                b.check(dict(r, **change), text)

    def test_blind(self):
        row = b.drafts()[0]
        with patch("book_drafts.ask", side_effect=EOFError), patch("builtins.print") as out:
            with self.assertRaises(EOFError):
                b.review(row, "passage")
            self.assertNotIn(row["answer"], str(out.call_args_list))

    def test_no_reveal_after_one_answer(self):
        with patch("book_drafts.ask", side_effect=["attempt", EOFError]), patch("builtins.print") as out:
            with self.assertRaises(EOFError):
                b.review(b.drafts()[0], "excerpt")
            self.assertEqual(out.call_count, 3)

    def test_refusal_has_no_value(self):
        r = next(r for r in b.drafts() if r["kind"] == "ambiguous")
        with self.assertRaises(ValueError):
            b.check(dict(r, sha256=b.digest("x"), answer="x"), "x")
