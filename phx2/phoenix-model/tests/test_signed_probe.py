import unittest
from unittest.mock import patch
import signed_probe as s


class Signed(unittest.TestCase):
    def test_follow_wrong_relation(self):
        with patch.object(s.p.dual, "predict", return_value="005") as call:
            self.assertEqual(s.subtract(None, ("8","3"), 0), "-5")
            call.assert_called_once_with(None, (1,"3","8"))
