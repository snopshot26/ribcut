"""Regression cases for a crop crossing a seam or touching an outer cylinder."""

import json
from math import pi
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ribcut as rc


class Resize(unittest.TestCase):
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

    def imported(self, shape, diameter):
        path = self.root / "source.step"
        shape.exportStep(str(path))
        solid = rc.load_step(path)
        hole, = [h for h in rc.candidates(solid) if rc.matches(h["diameter_mm"], diameter)]
        return solid, hole

    def test_resizing_keeps_shared_faces_intact(self):
        part, v = rc.Part, rc.App.Vector
        plate = part.makeBox(40, 16, 6, v(-20, -8, 0)).cut(part.makeCylinder(3, 6))
        for x in (12, -12):
            with self.subTest(x=x):
                source, hole = self.imported(plate.cut(part.makeCylinder(2, 6, v(x, 0, 0))), 4)
                face = hole["face"]
                geometry, radii, point, blank, _, _ = rc.prepare(source, face, 24, [-0.1, 0, 0.1])
                # The edge of the square bisects the neighbouring bore.
                expected = (20*16 - pi*(2**2 + 3**2/2))*6
                self.assertAlmostEqual(blank.Volume, expected, delta=1e-6)
                before = [s.exportBrepToString() for s in (source, blank)]
                for radius in radii:
                    trial = rc.resize(blank, *geometry, radius, point)
                    self.assertAlmostEqual(trial.Volume, expected + pi*(4 - radius**2)*6, delta=1e-6)
                    self.assertEqual([s.exportBrepToString() for s in (source, blank)], before)
                output = self.root / str(x)
                report = rc.generate(source, face, output, auto_width=True)
                self.assertEqual(report["face"], face)
                self.assertEqual(report["width_mm"], 24)
                for item, radius in zip(report["variants"], radii, strict=True):
                    reopened = rc.load_step(output / item["step"])
                    rc.resolve_bore(reopened, dict(hole, diameter_mm=2*radius))
                    self.assertAlmostEqual(reopened.Volume, expected + pi*(4 - radius**2)*6, delta=1e-6)

    def test_tangent_washer_does_not_gain_material(self):
        # A tiny centre offset reproduces STEP roundoff at the tangency.
        washer = rc.Part.makeCylinder(12, 2.5).cut(
            rc.Part.makeCylinder(6.75, 2.5, rc.App.Vector(0, 1e-12, 0)))
        source, hole = self.imported(washer, 13.5)
        plan = rc.plan(source, hole["face"])
        self.assertAlmostEqual(plan["blank_volume_mm3"], source.Volume, delta=1e-6)
        output = self.root / "washer"
        report = rc.generate(source, hole["face"], output, max_retained=100)
        for item, diameter in zip(report["variants"], (13.4, 13.5, 13.6), strict=True):
            trial = rc.load_step(output / item["step"])
            rc.resolve_bore(trial, dict(hole, diameter_mm=diameter))
            self.assertAlmostEqual(trial.Volume, pi*(12**2 - (diameter/2)**2)*2.5, delta=1e-6)
        # A real overlap must still trim material.
        clipped = rc.plan(source, hole["face"], width=23.9)
        self.assertLess(clipped["blank_volume_mm3"], source.Volume - 0.1)

    def test_a_spurious_oversized_intersection_is_rejected(self):
        # Reproduce a broken boolean even when the part fits the prism.
        # Refinement of this intersection cannot reproduce the original.
        part, v = rc.Part, rc.App.Vector
        original = part.makeCylinder(12, 2.5)
        wrong = part.makeCylinder(12, 3)
        source = SimpleNamespace(BoundBox=original.BoundBox, Volume=original.Volume,
                                 cut=original.cut, common=lambda prism: wrong)
        for width in (24, 20):
            with self.subTest(width=width), self.assertRaises(rc.Refusal) as caught:
                rc.crop(source, v(0, 0, 0), v(0, 0, 1), width)
            self.assertEqual(caught.exception.code, "volume_mismatch")

    def test_legacy_mesh_requires_reproducing_the_original_hash(self):
        # Recreate the pre-copy triangulation on the active CAD build.
        path = Path(rc.__file__).parent / "examples" / "bracket.step"
        source = rc.load_step(path)
        face, = [h["face"] for h in rc.candidates(source) if h["depth_mm"] > 10]
        out = self.root / "series"
        manifest = out / "manifest.json"
        report = rc.generate(source, face, out, source_hash=rc.digest(path))
        geometry, radii, tip, blank, _, _ = rc.prepare(source, face, 24, [-0.1, 0, 0.1])
        cut, _ = rc.resize_cut(blank, *geometry, radii[0], tip)
        legacy = rc.export(rc.valid(cut.removeSplitter()), self.root, "old")
        (out / "01.stl").write_bytes((self.root / "old.stl").read_bytes())
        report["variants"][0]["stl_sha256"] = legacy["stl_sha256"]
        export = rc.export

        def different_triangulation(shape, folder, name):
            # Some CAD builds produce the same triangles for both methods.
            # Exercise the mismatch branch there too.
            item = export(shape, folder, name)
            if name == "01":
                item["stl_sha256"] = "0"*64
            return item

        with patch.object(rc, "export", side_effect=different_triangulation):
            target = self.root / "rejected"
            manifest.write_text(json.dumps(report))
            with patch.object(rc, "legacy_mesh_matches", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "STL differs"):
                    rc.apply(path, out, target, 1)
                report["resize_method"] = None
                manifest.write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "Unknown trial resize method"):
                    rc.apply(path, out, target, 1)

            del report["resize_method"]
            manifest.write_text(json.dumps(report))
            applied = rc.apply(path, out, self.root / "full", 1)
            self.assertEqual(applied["selected_trial"]["stl_sha256"], legacy["stl_sha256"])
            (out / "01.stl").write_bytes((out / "03.stl").read_bytes())
            report["variants"][0]["stl_sha256"] = rc.digest(out / "01.stl")
            manifest.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "STL differs"):
                rc.apply(path, out, target, 1)
            self.assertFalse(target.exists())
