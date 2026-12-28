"""Preview the same trial geometry as generate, stopping before the first resize."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


class PlanOptions(unittest.TestCase):
    def test_bad_options_before_import(self):
        with patch.object(rc, "cad", side_effect=AssertionError):
            for options in (dict(width=0), dict(auto_width=1), dict(compensation=.1),
                            dict(insert="cnc-m2x3", mode="diameter"), dict(deltas="0,0")):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    rc.plan("missing.step", 1, **options)
            with self.assertRaisesRegex(ValueError, "face"):
                rc.plan("missing.step", 0)


class PlanGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.source = Path(rc.__file__).resolve().parent / "examples/bracket.step"
        cls.shape = rc.load_step(cls.source)
        cls.face, = [h["face"] for h in rc.candidates(cls.shape) if h["depth_mm"] > 10]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_limit_stops_oversized_crop_before_export(self):
        target = self.root / "trials"
        for value in (True, -1, 0, 100.1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "percentage"):
                rc.generate(self.shape, self.face, target, max_retained=value)
        with patch.object(rc, "resize_trial", side_effect=AssertionError), \
                patch.object(rc, "new_run", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "Crop retains 100%"):
                rc.generate(self.shape, self.face, target, width=90, auto_width=True, max_retained=50)
        result = subprocess.run([sys.executable, rc.__file__, "generate", self.source, target,
                                 "--face", str(self.face), "--auto-width", "--max-retained", "20"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Crop retains", result.stderr)
        self.assertFalse(target.exists())
        limit = rc.plan(self.shape, self.face)["retained_percent"]
        rc.generate(self.shape, self.face, target, max_retained=limit)
        self.assertTrue((target / "manifest.json").is_file())

    def test_cli_matches_desktop_positional_generate(self):
        raw = subprocess.check_output([sys.executable, rc.__file__, "plan", self.source,
                                       "--face", str(self.face), "--mode", "radius",
                                       "--deltas=-.05,0,.05", "--auto-width"], cwd=self.root)
        data = json.loads(raw)
        self.assertEqual(list(self.root.iterdir()), [])
        run = rc.generate(self.shape, self.face, self.root / "run", 24, "-.05,0,.05", "radius", 2,
                          auto_width=True)
        for key in ("width_mm", "auto_width", "face", "diameter_mm", "depth_mm", "start_mm", "axis",
                    "input_mode", "input_deltas_mm"):
            self.assertEqual(data[key], run[key])
        self.assertEqual(data["trial_diameters_mm"], [v["diameter_mm"] for v in run["variants"]])
        self.assertEqual(data["hole_type"], "blind")
        volume = run["variants"][1]["volume_mm3"]
        self.assertAlmostEqual(data["blank_volume_mm3"], volume)
        self.assertAlmostEqual(data["retained_percent"], 100*volume/run["source_volume_mm3"])
        self.assertEqual(run["full_part"]["id"], "02")
        self.assertNotIn("retained_percent", run)
        self.assertNotIn("variants", data)

    def test_no_export_even_for_whole_part(self):
        with patch.object(rc, "resize", side_effect=AssertionError), \
                patch.object(rc, "new_run", side_effect=AssertionError), \
                patch.object(rc, "export", side_effect=AssertionError):
            data = rc.plan(self.shape, self.face, width=90)
        self.assertAlmostEqual(data["retained_percent"], 100.)
        self.assertNotIn("auto_width", data)
        self.assertTrue({"radial_stock", "crop_connectivity"} <= set(data["checked"]))
        self.assertTrue({"resize", "mesh", "printer_fit"} <= set(data["unchecked"]))
        self.assertFalse(data["generation_guaranteed"])

    def test_insert_depth_checked_but_resized_wall_deferred(self):
        options = dict(width=7., insert="cnc-m3x5.7", compensation=.08, insert_step=.05)
        data = rc.plan(self.shape, self.face, **options)
        self.assertTrue(rc.matches(data["trial_diameters_mm"], [4.03, 4.08, 4.13]))
        self.assertIn("insert_depth", data["checked"])
        self.assertIn("insert_walls", data["unchecked"])
        self.assertIs(data["insert"]["wall_checked"], False)
        with self.assertRaisesRegex(ValueError, "wall in the coupon"):
            rc.generate(self.shape, self.face, self.root / "run", **options)
        expanded = rc.plan(self.shape, self.face, auto_width=True, **options)
        self.assertEqual(expanded["auto_width"]["reason"], "expanded")
        self.assertAlmostEqual(expanded["width_mm"], 7.82)

    def test_reject_before_crop(self):
        shallow = next(h["face"] for h in rc.candidates(self.shape) if h["depth_mm"] < 4)
        with patch.object(rc, "crop", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "depth"):
                rc.plan(self.shape, shallow, insert="cnc-m3x5.7")
            with self.assertRaisesRegex(ValueError, "stock"):
                rc.plan(self.shape, self.face, deltas="6", auto_width=True)
