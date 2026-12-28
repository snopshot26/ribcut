"""Width selection uses the entire connected intersection and replays its size."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


class WidthOptions(unittest.TestCase):
    def test_reject_impossible_width_sequence(self):
        path = Path(__file__).parent / "examples" / "trials" / "manifest.json"
        data = json.loads(path.read_bytes())
        for attempts, reason in (([.25], "requested"), ([24, 18], "disconnected"),
                                 ([24, 21, 20], "disconnected")):
            data.update(width_mm=attempts[-1], auto_width=dict(
                requested_mm=attempts[0], attempted_mm=attempts, reason=reason))
            with self.subTest(attempts=attempts), self.assertRaisesRegex(ValueError, "width"):
                rc.check_labels(data)

    def test_invalid(self):
        for width in (0, -1, True, float("inf"), float("nan")):
            with self.subTest(width=width), self.assertRaises(ValueError):
                rc.settings("0", "diameter", width)
        with self.assertRaises(ValueError):
            rc.generate(None, 1, None, auto_width="false")


class AutoWidth(unittest.TestCase):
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

    @staticmethod
    def fork(bridge=16, stacked=False):
        # Two arms connected only at the far end. The second arm is beside
        # the bore or directly above it, separated by air in either case.
        part, v = rc.Part, rc.App.Vector
        arm = part.makeBox(12, bridge+10, 6, v(-6, -10, 0))
        if stacked:
            second = part.makeBox(12, bridge+10, 3, v(-6, -10, 10))
            end = part.makeBox(12, 3, 13, v(-6, bridge, 0))
        else:
            second = part.makeBox(4, bridge+10, 6, v(10, -10, 0))
            end = part.makeBox(20, 3, 6, v(-6, bridge, 0))
        solid = arm.fuse(end).fuse(second).cut(part.makeCylinder(1.5, 7)).removeSplitter()
        hole, = rc.candidates(solid)
        return solid, hole["face"]

    def test_oblique_fork_cli_replay_and_fixed_agreement(self):
        solid, _ = self.fork()
        solid.rotate(rc.App.Vector(), rc.App.Vector(0, 1, 0), 33)
        source = self.root / "fork.step"
        solid.exportStep(str(source))
        shape = rc.load_step(source)
        hole, = rc.candidates(shape)
        face = hole["face"]
        with self.assertRaisesRegex(ValueError, "connected"):
            rc.generate(shape, face, self.run)
        self.assertFalse(self.run.exists())
        subprocess.run([sys.executable, rc.__file__, "generate", source, self.run,
                        "--face", str(face), "--auto-width", "--plate"],
                       check=True, stdout=subprocess.DEVNULL)
        data = json.loads((self.run / "manifest.json").read_bytes())
        self.assertEqual(data["width_mm"], 18)
        self.assertEqual(data["auto_width"], dict(requested_mm=24, attempted_mm=[24, 21, 18],
                                                  reason="disconnected"))
        fixed = rc.generate(shape, face, self.root / "fixed", width=18)
        self.assertNotIn("auto_width", fixed)
        for a, b in zip(fixed["variants"], data["variants"]):
            self.assertEqual(a["stl_sha256"], b["stl_sha256"])
        with patch.object(rc, "adaptive_crop", side_effect=AssertionError):
            full = rc.apply(source, self.run, self.root / "full", 1)
            packed = rc.plate(self.run, self.root / "packed")
        for replay in (full, packed):
            self.assertEqual(replay["auto_width"], data["auto_width"])
            self.assertEqual(replay["width_mm"], 18)
        self.assertEqual(data["plate"], packed["plate"])
        data["width_mm"] = 24
        (self.run / "manifest.json").write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "width"):
            rc.plate(self.run, self.root / "bad")

    def test_wider_when_no_narrower_can_work(self):
        data = rc.generate(*self.fork(stacked=True), self.run, auto_width=True, deltas="0")
        self.assertEqual(data["width_mm"], 36)
        self.assertGreater(rc.load_step(self.run / "01.step").BoundBox.ZLength, 12)

    def test_bounded_failure(self):
        with self.assertRaisesRegex(ValueError, "No connected crop.*48"):
            rc.generate(*self.fork(30, stacked=True), self.run, auto_width=True)
        self.assertFalse(self.run.exists())

    def test_expand_for_stock_and_insert(self):
        for i, opts in enumerate(({}, dict(insert="cnc-m2x3"))):
            result = rc.generate(*self.fork(), self.root / str(i), width=2, auto_width=True, **opts)
            rc.check_labels(result)
            self.assertEqual(result["auto_width"]["reason"], "expanded")
            self.assertGreater(result["width_mm"], 6.2 if i else 3.9)
        for opts, error in ((dict(deltas="-3"), "small"), (dict(deltas="10"), "stock"),
                            (dict(insert="cnc-m4x8.1"), "depth"), (dict(deltas=".001"), "spacing")):
            with self.subTest(opts=opts), self.assertRaisesRegex(ValueError, error):
                rc.generate(*self.fork(), self.run, width=2, auto_width=True, **opts)
            self.assertFalse(self.run.exists())

    def test_contained_shape_skips_prism(self):
        solid, face = self.fork()
        with patch.object(rc.Part, "makePolygon", side_effect=AssertionError):
            data = rc.generate(solid, face, self.run, auto_width=True, width=80, deltas="0")
        self.assertEqual(data["auto_width"]["reason"], "requested")
        self.assertAlmostEqual(data["variants"][0]["volume_mm3"], solid.Volume)
