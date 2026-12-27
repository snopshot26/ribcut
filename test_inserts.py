"""Heat-set insert profiles, straight depth and reproduction of a printed trial."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ribcut as rc


class Profiles(unittest.TestCase):
    def test_catalog_without_freecad(self):
        raw = subprocess.check_output([sys.executable, "-S", rc.__file__, "inserts"])
        catalog = json.loads(raw)
        self.assertEqual(set(catalog), {"cnc-m2x3", "cnc-m3x5.7", "cnc-m4x8.1"})
        for key, dimensions in (("cnc-m2x3", [3., 3.6, 3.2, 1.3]),
                                ("cnc-m3x5.7", [5.7, 4.6, 4., 1.6]),
                                ("cnc-m4x8.1", [8.1, 6.3, 5.7, 2.1])):
            profile = catalog[key]
            self.assertEqual([profile[k] for k in ("length_mm", "outer_diameter_mm",
                                                    "pilot_mm", "min_wall_mm")], dimensions)
            self.assertFalse(profile["wall_checked"])
            self.assertIn("cnckitchen.com", profile["source"])

    def test_invalid_options_before_import(self):
        for args in (dict(insert="M3"), dict(insert_step=.1), dict(compensation=0),
                     dict(insert="cnc-m2x3", mode="diameter"), dict(insert="cnc-m2x3", deltas="0"),
                     dict(insert="cnc-m2x3", insert_step=.009), dict(insert="cnc-m2x3", insert_step=-1),
                     dict(insert="cnc-m2x3", compensation=-3), dict(insert="cnc-m2x3", insert_step=float("inf")),
                     dict(insert="cnc-m2x3", compensation=float("nan"))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                rc.generate(None, 1, None, **args)

    def test_positive_correction(self):
        plan = rc.insert_plan("cnc-m4x8.1", .05, .1)
        self.assertEqual(plan["trial_diameters_mm"], [5.75, 5.8, 5.85])


class InsertGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / "trials"
        self.out = self.root / "applied"

    def test_cli_profiles_plate_apply(self):
        source = Path(rc.__file__).parent / "examples/bracket.step"
        face, = [h["face"] for h in rc.candidates(rc.load_step(source)) if h["depth_mm"] > 10]
        subprocess.run([sys.executable, rc.__file__, "generate", source, self.run,
                        "--face", str(face), "--insert", "cnc-m3x5.7", "--plate"],
                       check=True, stdout=subprocess.DEVNULL)
        manifest = self.run / "manifest.json"
        data = json.loads(manifest.read_bytes())
        profile = data["insert"]
        packed = self.root / "packed"
        rc.plate(self.run, packed)
        self.assertEqual(json.loads((packed / "manifest.json").read_bytes())["insert"], profile)
        self.assertEqual(profile["hole_type"], "blind")
        self.assertEqual(data["input_deltas_mm"], [-.3, -.2, -.1])
        self.assertEqual(data["input_mode"], "diameter")
        for trial, target in zip(data["plate"]["objects"], (3.9, 4., 4.1)):
            bore, = rc.candidates(rc.load_step(self.run / (trial["id"] + ".step")))
            self.assertAlmostEqual(bore["diameter_mm"], target)
            self.assertAlmostEqual(trial["diameter_mm"], target)
        full = rc.apply(source, self.run, self.out, 2)
        self.assertEqual(full["insert"], profile)
        self.assertEqual(sorted(round(h["diameter_mm"], 3)
                                for h in rc.candidates(rc.load_step(self.out / "full-02.step"))),
                         [4., 5., 5., 5., 5.])
        for key, value in (("pilot_mm", 4.2), ("compensation_mm", .1), ("step_mm", .05),
                           ("id", "unknown"), ("hole_type", "through")):
            data["insert"] = dict(profile, **{key: value})
            manifest.write_text(json.dumps(data))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "[Ii]nsert"):
                rc.apply(source, self.run, self.root / "bad", 2)
            self.assertFalse((self.root / "bad").exists())

    @staticmethod
    def drilled(depth, floor=0., tip=False, width=15.):
        part, v = rc.Part, rc.App.Vector
        base = part.makeBox(width, width, depth + floor, v(-width/2, -width/2, 0))
        tool = part.makeCylinder(1.5, depth)
        if tip:
            tool = tool.fuse(part.makeCone(1.5, 0., 1.5, v(0, 0, depth)))
        solid = base.cut(tool)
        hole, = rc.candidates(solid)
        return solid, hole["face"]

    def test_through_min_depth_and_signed_compensation(self):
        data = rc.generate(*self.drilled(3.), self.run, insert="cnc-m2x3",
                           insert_step=.05, compensation=-.1)
        self.assertEqual(data["insert"]["hole_type"], "through")
        for trial, target in zip(data["variants"], (3.05, 3.1, 3.15)):
            bore, = rc.candidates(rc.load_step(self.run / trial["step"]))
            self.assertAlmostEqual(bore["diameter_mm"], target)

    def test_blind_min_depth(self):
        data = rc.generate(*self.drilled(9.1, 3.), self.run, insert="cnc-m4x8.1")
        self.assertEqual(data["insert"]["hole_type"], "blind")
        bore, = rc.candidates(rc.load_step(self.run / "02.step"))
        self.assertAlmostEqual(bore["diameter_mm"], 5.7)
        self.assertAlmostEqual(bore["depth_mm"], 9.1)

    def test_insufficient_stock_and_depth(self):
        for spec, error in (((8.09,), "straight depth"), ((9., 3.), "straight depth"),
                            ((9., 4., True), "straight depth"), ((10., 0., False, 6.5), "stock")):
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, error):
                rc.generate(*self.drilled(*spec), self.run, insert="cnc-m4x8.1")
            self.assertFalse(self.run.exists())
