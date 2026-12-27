import json
import math
from pathlib import Path
import tempfile
import unittest

import ribcut as rc


class Settings(unittest.TestCase):
    def test_radius_changes(self):
        self.assertEqual(rc.settings("-.05, 0, .05", "radius", 24), [-.1, 0, .1])

    def test_invalid_options(self):
        for spec in ("", "0,0", "0,NaN", "inf", "1,", "1e999", ",".join(map(str, range(21)))):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                rc.settings(spec, "diameter", 24)
        with self.assertRaises(ValueError):
            rc.settings("0", "diameter", math.nan)
        with self.assertRaises(ValueError):
            rc.settings("0", "distance", 24)

    def test_macro_syntax(self):
        path = Path(__file__).with_name("RibCut.FCMacro")
        compile(path.read_text(), str(path), "exec")


class Geometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.root = Path(cls.directory.name)
        rc.sample(cls.root)
        cls.source = cls.root / "bracket.step"
        cls.shape = rc.load_step(cls.source)
        cls.holes = list(rc.candidates(cls.shape))
        cls.face = next(h["face"] for h in cls.holes if h["depth_mm"] > 10)

    def test_resolution_guard(self):
        target = self.root / "unresolved"
        with self.assertRaisesRegex(ValueError, "spacing"):
            rc.generate(self.shape, self.face, target, deltas="0,1e-18")
        part = self.shape.copy()
        part.translate(rc.App.Vector(1e6, -1e6, 1e6))
        with self.assertRaisesRegex(ValueError, "precision"):
            rc.export(part, self.root, "distant")
        self.assertFalse((self.root / "distant.step").exists())

    def test_roundtrip(self):
        import Mesh
        self.assertEqual(len(self.holes), 5)
        original = rc.digest(self.source)
        output = self.root / "coupons"
        rc.generate(self.shape, self.face, output, apply=3, source_hash=original)
        self.assertEqual(original, rc.digest(self.source))
        data = json.loads((output / "manifest.json").read_text())
        self.assertEqual(original, data["source_sha256"])
        self.assertEqual(len(data["variants"]), 3)
        for trial, diameter in zip(data["variants"], [4.1, 4.2, 4.3]):
            part = rc.load_step(output / trial["step"])
            self.assertAlmostEqual(part.BoundBox.XLength, 24, places=5)
            self.assertAlmostEqual(part.BoundBox.YLength, 24, places=5)
            self.assertAlmostEqual(part.BoundBox.ZLength, 15, places=5)
            hole, = rc.candidates(part)
            self.assertAlmostEqual(hole["diameter_mm"], diameter)
            self.assertAlmostEqual(hole["depth_mm"], 13.)
            self.assertAlmostEqual(part.Volume, trial["volume_mm3"], places=4)
            for point, inside in [((8, 0, 6), True), ((-8, 0, 6), False),
                                  ((0, 0, 1), True), ((0, 0, 3), False)]:
                self.assertEqual(part.isInside(rc.App.Vector(*point), 1e-6, True), inside)
            mesh = Mesh.Mesh(str(output / trial["stl"]))
            self.assertTrue(mesh.isSolid())
            self.assertAlmostEqual(mesh.Volume / part.Volume, 1., places=3)
            for ext in ("step", "stl"):
                self.assertEqual(rc.digest(output / trial[ext]), trial[ext + "_sha256"])
        full = rc.load_step(output / data["full_part"]["step"])
        self.assertEqual(sorted(round(h["diameter_mm"], 3) for h in rc.candidates(full)),
                         [4.3, 5., 5., 5., 5.])
        self.assertAlmostEqual(self.shape.Volume - full.Volume,
                               math.pi*(2.15**2-2.1**2)*13, places=4)

    def test_through_hole_rotated(self):
        shape = self.shape.copy()
        shape.rotate(rc.App.Vector(), rc.App.Vector(0, 1, 0), 90)
        hole = next(h for h in rc.candidates(shape) if h["depth_mm"] < 4)
        output = self.root / "turned"
        rc.generate(shape, hole["face"], output, 11., "-.05", "radius")
        part = rc.load_step(output / "01.step")
        resized, = rc.candidates(part)
        self.assertAlmostEqual(abs(resized["axis"][0]), 1.)
        self.assertAlmostEqual(resized["diameter_mm"], 4.9)
        self.assertAlmostEqual(part.BoundBox.XLength, 3., places=5)

    def test_rejections(self):
        target = self.root / "unused"
        for args in [dict(face=0), dict(face=1), dict(face=self.face, width=4),
                     dict(face=self.face, deltas="5"), dict(face=self.face, deltas="-4.2"),
                     dict(face=self.face, apply=4)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                rc.generate(self.shape, output=target, **args)
            self.assertFalse(target.exists())
        with self.assertRaises(ValueError):
            rc.generate(self.shape, self.face, self.root)
        with self.assertRaises(ValueError):
            rc.valid(rc.Part.Compound([self.shape, rc.Part.makeBox(1, 1, 1, rc.App.Vector(66, 0, 0))]))
        self.assertEqual(list(rc.candidates(rc.Part.makeCylinder(3, 7))), [])

    def test_counterbore_rejected(self):
        part, v = rc.Part, rc.App.Vector
        shape = part.makeBox(15, 15, 10, v(-7, -7, 0))
        shape = shape.cut(part.makeCylinder(2, 12)).cut(part.makeCylinder(4, 4))
        for hole in rc.candidates(shape):
            with self.assertRaises(ValueError):
                rc.generate(shape, hole["face"], self.root / "counterbore")

    @staticmethod
    def drilled(angle=118, floor=3, flat=0):
        part, v = rc.Part, rc.App.Vector
        base = part.makeBox(12, 12, 7 + floor, v(-6, -6, 0))
        height = (1.5 - flat) / math.tan(math.radians(angle/2))
        cutter = part.makeCylinder(1.5, 7).fuse(part.makeCone(1.5, flat, height, v(0, 0, 7)))
        return base.cut(cutter)

    def test_drill_point_rotated(self):
        import Mesh
        v = rc.App.Vector
        source = self.drilled()
        source.rotate(v(), v(0, 1, 0), 90)
        source.translate(v(5, 2, -4))
        original = source.Volume
        hole, = rc.candidates(source)
        target = self.root / "drilled"
        data = rc.generate(source, hole["face"], target, width=4.2, apply=1)
        self.assertAlmostEqual(source.Volume, original)
        self.assertAlmostEqual(data["drill_point"]["included_angle_deg"], 118)
        self.assertAlmostEqual(data["drill_point"]["direction"][0], 1)
        for trial, diameter in zip(data["variants"] + [data["full_part"]], [2.9, 3, 3.1, 2.9]):
            with self.subTest(file=trial["step"]):
                part = rc.load_step(target / trial["step"])
                bore, = rc.candidates(part)
                self.assertAlmostEqual(bore["diameter_mm"], diameter)
                self.assertAlmostEqual(bore["depth_mm"], 7)
                height = diameter/2 / math.tan(math.radians(59))
                if trial is not data["full_part"]:
                    self.assertAlmostEqual(trial["point_depth_mm"], height)
                cone, = [f.Surface for f in part.Faces if isinstance(f.Surface, rc.Part.Cone)]
                self.assertAlmostEqual(math.degrees(abs(cone.SemiAngle))*2, 118)
                self.assertAlmostEqual((cone.Apex - v(12 + height, 2, -4)).Length, 0)
                width = 12 if trial is data["full_part"] else 4.2
                expected = width**2*10 - math.pi*(diameter/2)**2*(7 + height/3)
                self.assertAlmostEqual(part.Volume, expected, places=5)
                self.assertTrue(Mesh.Mesh(str(target / trial["stl"])).isSolid())

    def test_apply_drill_point(self):
        source = self.root / "point.step"
        self.drilled(90).exportStep(str(source))
        part = rc.load_step(source)
        hole, = rc.candidates(part)
        run, out = self.root / "point-trials", self.root / "point-full"
        record = rc.generate(part, hole["face"], run, width=4.2, deltas=".1",
                             source_hash=rc.digest(source))
        data = rc.apply(source, run, out, 1)
        self.assertAlmostEqual(data["selected_trial"]["point_depth_mm"], 1.55)
        full = rc.load_step(out / "full-01.step")
        cone, = [f.Surface for f in full.Faces if isinstance(f.Surface, rc.Part.Cone)]
        self.assertAlmostEqual(cone.Apex.z, 8.55)
        record["drill_point"]["included_angle_deg"] = 118
        (run / "manifest.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "Drill point"):
            rc.apply(source, run, self.root / "bad-point", 1)
        self.assertFalse((self.root / "bad-point").exists())

    def test_reject_unsupported_points(self):
        v = rc.App.Vector
        # The nominal tip fits in 1.62 mm of stock, the largest requested tip does not.
        unsafe = self.drilled(90).cut(rc.Part.makeCylinder(.1, 3, v(1.75, 0, 7.4)))
        obstruction = self.drilled(90).fuse(rc.Part.makeCylinder(.1, 1, v(0, 0, 7.9)))
        for name, part in [("thin", self.drilled(90, floor=1.62)), ("stock", unsafe),
                           ("obstruction", obstruction), ("truncated", self.drilled(flat=.5)),
                           ("acute", self.drilled(70)), ("shallow", self.drilled(160))]:
            with self.subTest(name=name):
                face = next(h["face"] for h in rc.candidates(part) if h["diameter_mm"] == 3)
                with self.assertRaisesRegex(ValueError, "drill point"):
                    rc.generate(part, face, self.root / name, width=4.2)
                self.assertFalse((self.root / name).exists())
