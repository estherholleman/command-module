"""Tests for skills/prospect-research/scripts/prospects.py. Run: python3 -m unittest discover -s plugins/command-module/tests -p 'test_prospects.py'"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parents[1] / "skills/prospect-research/scripts/prospects.py"
COMPANY = {"type": "company", "company": "acme", "name": "Acme Night Liner", "date": "2026-10-01"}
SIGNAL = {"type": "finding", "company": "acme", "kind": "signal", "claim": "Opens a route",
          "source": "https://a.example/x+31201234567", "source_date": "2026-09", "check": "confirmed",
          "date": "2026-10-01"}
APPROACH = {"type": "verdict", "company": "acme", "verdict": "approach", "reason": "New route",
            "date": "2026-10-01"}


class ProspectsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = pathlib.Path(folder.name) / "prospects.jsonl"

    def run_it(self, *args, lines=None):
        text = None if lines is None else lines if isinstance(lines, str) else json.dumps(lines)
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--db", str(self.db), "--today", "2026-12-28", *args],
                              input=text, capture_output=True, text=True)

    def add(self, *lines):
        result = self.run_it("add", lines=list(lines))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def refused(self, line, reason):
        before = self.db.read_bytes() if self.db.exists() else None
        result = self.run_it("add", lines=line)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(reason, result.stderr)
        self.assertEqual(self.db.read_bytes() if self.db.exists() else None, before)

    def test_adds_and_lists(self):
        self.add(COMPANY, SIGNAL, APPROACH)
        out = self.run_it("list", "--verdict", "approach").stdout
        self.assertIn("Acme Night Liner (acme): approach", out)
        self.assertIn("f0001 signal [confirmed] Opens a route", out)
        self.assertEqual(self.run_it("list", "--verdict", "drop").returncode, 1)

    def test_one_bad_line_refuses_the_whole_batch(self):
        self.refused([COMPANY, {"type": "verdict", "company": "other", "verdict": "drop", "reason": "x"}],
                     "input 2: company other is not in the record")
        self.assertFalse(self.db.exists())

    def test_refuses_bad_lines(self):
        self.add(COMPANY, SIGNAL)
        self.refused([COMPANY], "exists already")
        self.refused([{**SIGNAL, "claim": "Mail jan@acme.example"}], "contact details")
        self.refused([{**SIGNAL, "claim": "Call +31 20 123 4567"}], "contact details")
        self.refused([{k: v for k, v in SIGNAL.items() if k != "source"}], "needs a source")
        self.refused([{**SIGNAL, "chek": "x"}], "unknown field chek")
        self.refused([{**SIGNAL, "check": "sure"}], "check must be one of")
        self.refused([{**SIGNAL, "replaces": "f0099"}], "replaces f0099")
        self.refused([{**APPROACH, "date": "28-12-2026"}], "YYYY-MM-DD")
        self.refused("{broken", "not valid JSON")
        self.refused([1], "type must be")

    def test_phone_numbers_are_told_apart_from_figures(self):
        self.add(COMPANY)
        for claim in ("Made 47,250,000 euros in 2023-2024 on 122 days", "26,000 (2024) - 30.000 guests",
                      "0.0123456789 of sales", "Runs from 01-02-2027 to 03-04-2027", "2026-04-12 until 2027-04-12",
                      "Loss of 14.900.000 in 2025", "Aircraft 005, 006 and 007"):
            self.add({**SIGNAL, "claim": claim})
        for number in ("+31 20 123 4567", "+31 (0)20 123 45 67", "0031201234567", "06 12345678", "020-1234567",
                       "(020) 123 45 67", "06-12 34 56 78"):
            self.refused([{**SIGNAL, "claim": f"Call {number} now"}], "contact details")

    def test_ref_replaces_within_one_input(self):
        out = self.add(COMPANY, {**SIGNAL, "ref": "old", "check": "wrong"},
                       {**SIGNAL, "claim": "No route", "replaces": "old"})
        self.assertIn("f0002 acme: No route", out)
        self.assertNotIn('"ref"', self.db.read_text())
        self.assertIn('"replaces": "f0001"', self.db.read_text())
        self.refused([{**SIGNAL, "ref": "a"}, {**SIGNAL, "ref": "a"}], "ref must be text")

    def test_alias_is_added_later(self):
        self.add(COMPANY)
        self.assertEqual(self.run_it("match", "Zebra Tours").returncode, 1)
        self.add({"type": "alias", "company": "acme", "alias": "Zebra Tours"})
        self.assertIn("Zebra Tours (acme, 1.00)", self.run_it("match", "Zebra Tours").stdout)

    def test_check_names_verdicts_without_evidence(self):
        self.add(COMPANY, APPROACH)
        self.assertIn("without a confirmed finding (1): Acme Night Liner", self.run_it("check").stdout)
        self.add(SIGNAL)
        self.assertNotIn("without a confirmed finding", self.run_it("check").stdout)

    def test_summary_and_totals(self):
        self.add(COMPANY, SIGNAL, APPROACH)
        out = self.run_it("changes", "--since", "2026-01-01", "--summary").stdout
        self.assertNotIn("Opens a route", out)
        self.assertIn("Totals now: 1 approach.", out)

    def test_correction_replaces_the_old_finding(self):
        self.add(COMPANY, SIGNAL, APPROACH)
        self.add({**SIGNAL, "claim": "Route cancelled", "replaces": "f0001", "date": "2026-12-28"},
                 {**APPROACH, "verdict": "drop", "reason": "No route", "date": "2026-12-28"})
        out = self.run_it("list").stdout
        self.assertNotIn("Opens a route", out)
        out = self.run_it("changes", "--since", "2026-12-01").stdout
        self.assertIn("approach -> drop. No route", out)
        self.assertIn("replaces: Opens a route", out)
        self.assertNotIn("new in the record", out)
        self.assertEqual(len(self.db.read_text().splitlines()), 5)

    def test_similar_names(self):
        out = self.add(COMPANY, {"type": "company", "company": "other", "name": "Acmeliner"})
        self.assertIn("Acmeliner resembles Acme Night Liner (acme, 0.78)", out)
        self.assertEqual(self.run_it("match", "Zebra Tours").returncode, 1)

    def test_stale(self):
        self.add(COMPANY, SIGNAL, APPROACH)
        self.assertIn("last checked 2026-10-01", self.run_it("stale").stdout)
        self.add({**APPROACH, "date": "2026-12-28"})
        self.assertEqual(self.run_it("stale").returncode, 1)

    def test_damaged_record_is_never_written_to(self):
        self.add(COMPANY)
        with open(self.db, "a") as handle:
            handle.write("{broken\n")
        self.refused([SIGNAL], "not valid JSON")
        self.assertEqual(self.run_it("check").returncode, 2)

    def test_missing_final_newline(self):
        self.add(COMPANY)
        self.db.write_text(self.db.read_text().rstrip("\n"))
        self.add(SIGNAL)
        self.assertEqual(self.run_it("check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
