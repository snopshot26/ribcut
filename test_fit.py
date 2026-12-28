"""Synthetic observations only. No FreeCAD bindings or printed specimens required."""

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import fit


ROOT = Path(__file__).resolve().parent
TRIALS = ROOT / "examples" / "trials"


def specimen(build="1", trial="01", kind="coupon", verdict="pass", series="A", **changes):
    row = dict(series=series, build=build, trial=trial, kind=kind, verdict=verdict,
               code=f"{series}-{build}-{trial}-{kind}", nominal_mm={"01": 4.1, "02": 4.2, "03": 4.3}[trial],
               bed_position="left", measured_bore_mm=4.02, measured_wall_mm=2.1, depth_mm=2,
               resolution_mm=0.01, seat_offset_mm=-0.1, tilt_deg=1, crack="no", notes="")
    return dict(row, **changes)


def complete():
    return [specimen(build, trial, kind, "fail" if trial == "03" else "pass")
            for build in ("1", "2", "3") for trial in ("01", "02", "03") for kind in ("coupon", "part")]


class Fit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.log = self.folder / "fit.csv"

    def write(self, rows):
        with self.log.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=fit.HEADER)
            writer.writeheader()
            writer.writerows(rows)

    def cli(self, expected, *args, trials=TRIALS, env=None):
        result = subprocess.run([sys.executable, "-S", ROOT / "ribcut.py", "fit", trials, self.log, *args],
                                text=True, capture_output=True, env=env)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_complete(self):
        self.write(reversed(complete()))
        report = json.loads(self.cli(0, "--json"))
        self.assertEqual(report["status"], "agreement")
        self.assertEqual(report["totals"], dict(expected=9, comparable=9, both_fail=3, both_pass=6,
                         agreement=9, agreement_rate=1, missing=0, inconclusive=0, false_accepts=0, false_rejects=0))
        self.assertEqual(report["series"][0]["trials"][2]["both_fail"], 3)
        self.assertEqual(len(report["pairs"]), 9)

    def test_ascii_output(self):
        rows = complete()
        rows[0]["code"] = "測試"
        self.write(rows)
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        output = self.cli(0, env=env)
        self.assertIn("Fit comparison: agreement", output)
        self.assertIn(r"\u6e2c\u8a66", output)
        self.assertEqual(json.loads(self.cli(0, "--json", env=env))["pairs"][0]["coupon"]["code"], "測試")

    def test_nominal_tolerance(self):
        for trial, value in [("01", "4.099999"), ("02", "4.200001"), ("02", "4.199999")]:
            with self.subTest(value=value):
                self.write([specimen(trial=trial, nominal_mm=value)])
                self.assertEqual(fit.evaluate(TRIALS, self.log)["totals"]["expected"], 3)
        for value in ("4.200001000001", "4.199998999999"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "nominal_mm"):
                self.write([specimen(trial="02", nominal_mm=value)])
                fit.evaluate(TRIALS, self.log)

    def test_discordance_and_missing(self):
        rows = [specimen(), specimen(kind="part", verdict="fail", crack="yes"),
                specimen("2", verdict="fail"), specimen("2", kind="part"),
                specimen("2", "02", verdict="inconclusive", measured_bore_mm="", notes="lost, unmeasured"),
                specimen("2", "02", "part"), specimen("2", "03", "part")]
        self.write(rows)
        report = json.loads(self.cli(1, "--json"))
        self.assertEqual(report["totals"], dict(expected=6, comparable=2, both_fail=0, both_pass=0,
                         agreement=0, agreement_rate=0, missing=3, inconclusive=1, false_accepts=1, false_rejects=1))
        self.assertEqual(report["series"][0]["trials"][0]["false_accepts"], 1)
        self.assertEqual(report["series"][0]["trials"][0]["false_rejects"], 1)
        self.assertEqual([r["outcome"] for r in report["pairs"]],
                         ["false_accept", "false_reject", "missing", "inconclusive", "missing", "missing"])
        self.assertIsNone(report["pairs"][2]["coupon"])
        self.assertIsNone(report["pairs"][2]["part"])
        self.assertEqual(report["pairs"][3]["coupon"]["notes"], "lost, unmeasured")
        self.assertIn("false accepts 1", self.cli(1))

    def test_no_pooling_or_partial_success(self):
        rows = complete()
        self.write(rows[:12])
        self.cli(3)
        self.write(rows + [specimen(series="B", kind="part")])
        report = fit.evaluate(TRIALS, self.log)
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(report["series"][1]["totals"]["missing"], 3)
        self.write(rows[:-1])
        self.cli(3)
        rows[0]["verdict"] = "fail"
        self.write(rows)
        self.assertIn("false rejects 1", self.cli(3))
        rows[0].update(verdict="inconclusive", notes="unclear")
        self.write(rows)
        self.assertIn("inconclusive 1", self.cli(3))

    def test_template(self):
        self.log = ROOT / "fit-log.csv"
        report = json.loads(self.cli(3, "--json"))
        self.assertIsNone(report["totals"]["agreement_rate"])
        self.assertEqual(report["pairs"], [])

    def test_validation(self):
        baseline = specimen()
        invalid = dict(series=" ", build="", code="", trial="04", kind="full", nominal_mm="4.2",
                       measured_bore_mm="nan", measured_wall_mm="1e999", depth_mm="-2", resolution_mm=0,
                       tilt_deg=181, seat_offset_mm="inf", verdict="maybe", crack="unknown")
        for field, value in [*invalid.items(), ("crack", "yes"), ("verdict", "inconclusive"),
                             ("measured_wall_mm", ""), ("nominal_mm", ""), ("trial", "1.0")]:
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "line 2"):
                self.write([dict(baseline, **{field: value})])
                fit.evaluate(TRIALS, self.log)
        self.write([baseline, dict(baseline, trial="1", code="other")])
        self.assertIn("duplicate observation", self.cli(2, "--json"))
        self.write([baseline, dict(baseline, series="B")])
        self.assertIn("duplicate specimen", self.cli(2))

    def test_invalid_csv(self):
        header = (ROOT / "fit-log.csv").read_text()
        for data in ("", header.replace("notes", "trial"), header + "\n", header + "too,few\n",
                     header + "," * 16, header + '"unfinished'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.log.write_text(data)
                fit.evaluate(TRIALS, self.log)

    def test_manifest(self):
        self.write(complete())
        text = (TRIALS / "manifest.json").read_text()
        path = self.folder / "manifest.json"
        for raw in ("{", "[]", text.replace('"01"', '"02"'), text.replace("4.1000000000000005", "4.12"),
                    text.replace('"schema": 1', '"schema": 1, "schema": 1'),
                    text.replace("-0.1", "NaN"), text.replace("-0.1", "false")):
            with self.subTest(raw=raw[:40]), self.assertRaisesRegex(ValueError, "manifest.json"):
                path.write_text(raw)
                fit.evaluate(self.folder, self.log)
        self.assertIn("manifest.json", self.cli(2, trials=self.folder))
