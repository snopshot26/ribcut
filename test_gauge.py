"""Synthetic controls for the separate plain-gauge comparison. No CAD required."""

import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import fit
import gauge
from test_fit import complete, specimen


ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
TRIALS = EXAMPLES / "trials"


def write(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


class Gauge(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.plan, self.log, self.controls = [self.folder / name for name in
                                              ("plan.csv", "fit.csv", "gauges.csv")]
        with (EXAMPLES / "series-synthetic.csv").open(encoding="utf-8") as stream:
            self.spec = dict(next(csv.DictReader(stream)), series="A")
        self.rows = complete()
        self.gauges = []
        for row in self.rows:
            if row["kind"] == "coupon":
                control = dict(row, code="g" + row["code"])
                del control["kind"]
                self.gauges.append(control)
        write(self.plan, gauge.PLAN, [self.spec])
        write(self.log, fit.HEADER, self.rows)
        write(self.controls, gauge.GAUGE, reversed(self.gauges))

    def evaluate(self):
        return gauge.evaluate(TRIALS, self.plan, self.log, self.controls)

    def cli(self, code, *args):
        command = [sys.executable, "-S", ROOT / "gauge.py", TRIALS,
                   self.plan, self.log, self.controls, *args]
        result = subprocess.run(command, cwd=self.folder, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        if code == 2:
            self.assertFalse(result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_blank_and_wholly_absent_builds(self):
        self.log = ROOT / "fit-log.csv"
        self.controls = ROOT / "gauge-log.csv"
        report = json.loads(self.cli(3, "--json"))
        self.assertEqual(len(report["rows"]), 9)
        self.assertEqual(report["totals"]["missing_gauges"], 9)
        self.assertEqual(report["totals"]["coupon_vs_part"]["missing"], 9)
        self.plan = ROOT / "series-plan.csv"
        self.assertEqual(json.loads(self.cli(3, "--json"))["rows"], [])

    def test_synthetic_gaps(self):
        self.plan = EXAMPLES / "series-synthetic.csv"
        self.log = EXAMPLES / "fit-gap-synthetic.csv"
        self.controls = EXAMPLES / "gauge-synthetic.csv"
        report = json.loads(self.cli(1, "--json"))
        totals = report["totals"]
        self.assertEqual((totals["expected"], totals["complete"], totals["missing_gauges"]), (9, 6, 1))
        self.assertEqual((totals["comparable_predictions"], totals["disagreements"]), (7, 1))
        self.assertEqual(totals["matches_on_complete"], dict(coupon=5, gauge=6))
        self.assertEqual(totals["coupon_vs_part"]["false_accepts"], 1)
        self.assertEqual(totals["coupon_vs_part"]["comparable"], 8)
        self.assertEqual(totals["gauge_vs_part"]["false_accepts"], 0)
        self.assertEqual(totals["gauge_vs_part"]["comparable"], 6)
        rows = {(r["build"], r["trial"]): r for r in report["rows"]}
        self.assertIsNone(rows["1", "02"]["gauge"])
        self.assertEqual(rows["2", "03"]["predictions"], "disagree")
        self.assertEqual(rows["2", "03"]["coupon_vs_part"], "false_accept")
        self.assertEqual(rows["2", "03"]["gauge_vs_part"], "both_fail")
        self.assertEqual(rows["3", "02"]["predictions"], "inconclusive")
        self.assertIsNone(rows["3", "03"]["part"])
        self.assertIn("coupon=pass gauge=fail part=fail", self.cli(1))

    def test_order_codes_and_all_failed(self):
        self.gauges[0].update(trial="1", nominal_mm="4.100001", code="G-測試")
        write(self.controls, gauge.GAUGE, reversed(self.gauges))
        report = json.loads(self.cli(0, "--json"))
        self.assertEqual(report["totals"]["complete"], 9)
        self.assertEqual(report["rows"][0]["gauge"]["code"], "G-測試")
        self.assertEqual(report["log_sha256"]["gauge"], hashlib.sha256(self.controls.read_bytes()).hexdigest())
        for row in self.gauges + self.rows:
            row["verdict"] = "fail"
        write(self.controls, gauge.GAUGE, self.gauges)
        write(self.log, fit.HEADER, self.rows)
        self.assertIn("both fail 9", self.cli(0))

    def test_independent_decisions_and_gaps(self):
        for change, outcome in ((dict(verdict="fail"), "false_reject"),
                                (dict(verdict="inconclusive", notes="uncertain"), "inconclusive"),
                                (None, "missing")):
            first = [] if change is None else [dict(self.gauges[0], **change)]
            write(self.controls, gauge.GAUGE, first + self.gauges[1:])
            result = self.evaluate()
            self.assertEqual(result["exit_code"], 3)
            self.assertEqual(result["rows"][0]["gauge_vs_part"], outcome)
            self.assertEqual(result["rows"][0]["coupon_vs_part"], "both_pass")
        # The gauge alone falsely accepts. Keep the result even without its coupon.
        self.gauges[2]["verdict"] = "pass"
        write(self.controls, gauge.GAUGE, self.gauges)
        write(self.log, fit.HEADER, [r for r in self.rows if r != specimen("1", "03", verdict="fail")])
        self.assertIn("coupon=missing gauge=pass part=fail", self.cli(1))

    def test_no_pooling_and_no_silent_drops(self):
        write(self.plan, gauge.PLAN, [self.spec, dict(self.spec, series="B", builds="1")])
        result = self.evaluate()
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(result["totals"]["expected"], 12)
        self.assertEqual(result["series"][1]["totals"]["missing_gauges"], 3)
        write(self.log, fit.HEADER, self.rows[:12])
        write(self.controls, gauge.GAUGE, self.gauges[:6])
        write(self.plan, gauge.PLAN, [dict(self.spec, builds="1 2")])
        self.assertEqual(self.evaluate()["exit_code"], 3)
        write(self.plan, gauge.PLAN, [self.spec])
        self.assertEqual(self.evaluate()["totals"]["missing_gauges"], 3)

    def test_fewer_diameters(self):
        manifest = json.loads((TRIALS / "manifest.json").read_bytes())
        for key in ("input_deltas_mm", "variants"):
            manifest[key].pop()
        raw = json.dumps(manifest).encode()
        (self.folder / "manifest.json").write_bytes(raw)
        write(self.plan, gauge.PLAN, [dict(self.spec, manifest_sha256=hashlib.sha256(raw).hexdigest())])
        write(self.log, fit.HEADER, [r for r in self.rows if r["trial"] != "03"])
        write(self.controls, gauge.GAUGE, [r for r in self.gauges if r["trial"] != "03"])
        report = gauge.evaluate(self.folder, self.plan, self.log, self.controls)
        self.assertEqual(report["totals"]["complete"], 6)
        self.assertEqual(report["exit_code"], 3)

    def test_bad_gauge(self):
        for field, value in (("series", "B"), ("build", "4"), ("trial", "04"),
                             ("nominal_mm", "4.10000101"), ("nominal_mm", "nan"),
                             ("verdict", "maybe"), ("verdict", "inconclusive"),
                             ("resolution_mm", "-1"), ("crack", "yes"), ("code", self.rows[-1]["code"])):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "gauge-log.csv line 2"):
                write(self.controls, gauge.GAUGE, [dict(self.gauges[0], **{field: value})])
                self.evaluate()
        for duplicate, error in ((dict(self.gauges[0], trial="1", code="new"), "duplicate gauge"),
                                 (dict(self.gauges[1], code=self.gauges[0]["code"]), "duplicate specimen")):
            write(self.controls, gauge.GAUGE, [self.gauges[0], duplicate])
            self.assertIn(error, self.cli(2, "--json"))
        header = (ROOT / "gauge-log.csv").read_text()
        for text in ("", header + "too,few\n", header + '"unfinished', header.replace("notes", "kind")):
            self.controls.write_text(text)
            with self.assertRaisesRegex(ValueError, "gauge-log.csv line"):
                self.evaluate()

    def test_bad_plan_or_fit(self):
        for change in (dict(builds="1 1"), dict(manifest_sha256="a"*64), dict(method=" "),
                       dict(acceptance="")):
            write(self.plan, gauge.PLAN, [dict(self.spec, **change)])
            with self.assertRaisesRegex(ValueError, "series-plan.csv line 2"):
                self.evaluate()
        write(self.plan, gauge.PLAN, [self.spec, self.spec])
        self.assertIn("duplicate series", self.cli(2))
        write(self.plan, gauge.PLAN, [dict(self.spec, builds="1 2")])
        self.assertIn("unplanned series/build", self.cli(2))
        write(self.log, fit.HEADER, [specimen(kind="gauge")])
        self.assertIn("invalid kind", self.cli(2))
