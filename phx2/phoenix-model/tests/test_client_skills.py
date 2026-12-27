"""Run the checkout client without site-packages, a vault, or a server."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client" / "main_client.py"


class ClientSkills(unittest.TestCase):
    def invoke(self, mode, raw, *options):
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run([sys.executable, "-B", "-S", str(CLIENT), "mini", mode, *options],
                                  input=raw if isinstance(raw, bytes) else raw.encode(),
                                  cwd=cwd, capture_output=True, timeout=5)
            self.assertFalse(list(Path(cwd).iterdir()))
        self.assertEqual(proc.stderr, b"")
        result = json.loads(proc.stdout)
        failed = result["source"] == "unavailable"
        self.assertEqual(proc.returncode, 2 if failed else 0)
        self.assertEqual(result["answer"] is None, failed)
        return result

    def test_flutter_contract(self):
        fixture = CLIENT.parents[1] / "phoenix-app/test/time_cases.json"
        for mode, text, answer, *rest in json.loads(fixture.read_text(encoding="utf-8")):
            with self.subTest(mode=mode, text=text):
                if answer is None:
                    expected = dict(source="unavailable", answer=None, error=rest[0])
                    if len(rest) > 1:
                        expected["row"] = rest[1]
                else:
                    expected = dict(source="deterministic", answer=answer,
                                    skill="workday" if mode == "work" else "duration")
                    if mode == "work":
                        expected["rows"] = rest[0]
                self.assertEqual(self.invoke(mode, text), expected)

    def test_offline_route(self):
        path = CLIENT.parents[1] / "phoenix-app/test/offline_cases.json"
        for text, skill, expected in json.loads(path.read_text(encoding="utf-8")):
            with self.subTest(text=text):
                result = self.invoke("offline", text)
                self.assertEqual(result.get("skill"), skill)
                key = "path" if skill == "guide" else "answer" if skill else "error"
                self.assertEqual(result[key], expected)
                if skill:
                    self.assertEqual(result["source"], "local_guide" if skill == "guide" else "deterministic")
        self.assertEqual(self.invoke("آفلاین", "1 km to m")["answer"], "1000 m")
        self.assertEqual(self.invoke("offline", "a" * 4097)["error"], "input_too_large")

    def test_unit_contract(self):
        path = CLIENT.parents[1] / "phoenix-app/test/unit_cases.json"
        for text, expected in json.loads(path.read_text(encoding="utf-8")):
            with self.subTest(text=text):
                result = self.invoke("convert", text)
                if expected is None:
                    self.assertEqual(result["error"], "invalid_conversion")
                else:
                    self.assertEqual(result, dict(source="deterministic", skill="units", answer=expected))
        self.assertEqual(self.invoke("تبدیل", "۲ متر به فوت")["answer"], "6.56168 ft")
        self.assertIsNone(self.invoke("convert", " " * 160 + "1 m to cm")["answer"])

    def test_shifts(self):
        self.assertEqual(self.invoke("کارکرد", "\ufeff۰۸:۳۰ تا ۱۲:۰۰\r\n13:00 to 17:15\r\n"),
                         dict(source="deterministic", skill="workday", rows=2, answer="7:45"))
        self.assertEqual(self.invoke("work", "00:00-12:00\n12:00-24:00")["answer"], "24:00")

    def test_durations(self):
        self.assertEqual(self.invoke("work", "٣:٣٠\n۰:۴۵\n1:00")["answer"], "5:15")
        self.assertEqual(self.invoke("جمع", "1:50 + ۲۳:۳۰")["answer"], "25:20")
        self.assertEqual(self.invoke("sum", "hello")["error"], "invalid_duration")
        self.assertEqual(self.invoke("work", "0:01\n"*32)["answer"], "0:32")

    def test_no_partial_totals(self):
        for tail, reason in [("11:59-14:00", "overlap_or_order"), ("2:00", "mixed_formats"),
                             ("22:00-01:00", "invalid_shift"), ("23:00-24:01", "invalid_shift"),
                             ("13:00-13:00", "invalid_shift"), ("13:60-16:00", "invalid_row"),
                             ("\n13:00-14:00", "invalid_row"), ("secret-marker", "invalid_row")]:
            self.assertEqual(self.invoke("work", "08:00-12:00\n"+tail),
                             dict(source="unavailable", answer=None, error=reason, row=2))
        self.assertEqual(self.invoke("work", "23:59\n0:02")["error"], "over_24_hours")

    def test_bounds(self):
        for raw, reason in [(b"", "empty_input"), (b"\xff", "invalid_utf8"),
                            ("0:00\n"*33, "row_count"), ("x"*4097, "input_too_large")]:
            self.assertEqual(self.invoke("work", raw)["error"], reason)

    def test_opt_in(self):
        self.assertEqual(self.invoke("ask", "1:10 + 2:20")["error"], "trusted_run_and_consent_required")
        self.assertEqual(self.invoke("ask", "hello", "--run", "missing", "--confirm-experimental"),
                         dict(source="unavailable", answer=None, error="mini_unavailable"))
