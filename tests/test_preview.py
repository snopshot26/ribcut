"""Desktop review uses the prepared crop before any output is created."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ribcut as rc


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.path = Path(rc.__file__).resolve().parent / "examples/bracket.step"
        cls.shape = rc.load_step(cls.path)
        cls.face, = [h["face"] for h in rc.candidates(cls.shape) if h["depth_mm"] > 10]

    def test_review_cancel_does_not_edit_source_or_export(self):
        initial = self.shape.exportBrepToString()
        raw = self.path.read_bytes()
        previews = []

        def cancel(source, blank, data):
            previews.append(data)
            self.assertAlmostEqual(blank.Volume, data["blank_volume_mm3"])
            self.assertAlmostEqual(source.Volume, data["source_volume_mm3"])
            self.assertAlmostEqual(data["retained_percent"], 22.43, places=2)
            self.assertAlmostEqual(blank.BoundBox.XLength, 24)
            # Only the positive X side of the retained boss has this rib.
            self.assertTrue(blank.isInside(rc.App.Vector(8, 0, 5), 1e-6, False))
            self.assertFalse(blank.isInside(rc.App.Vector(-8, 0, 5), 1e-6, False))
            source.translate(rc.App.Vector(22, 0, 0))
            blank.translate(rc.App.Vector(50, 0, 0))
            return None

        with patch.object(rc, "new_run", side_effect=AssertionError), \
                patch.object(rc, "resize", side_effect=AssertionError), \
                patch.object(rc, "export", side_effect=AssertionError):
            self.assertIsNone(rc.generate(self.shape, self.face, cancel))
        self.assertEqual(len(previews), 1)
        self.assertEqual(self.shape.exportBrepToString(), initial)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_review_exact_snapshot_and_whole_solid(self):
        plans = []

        with TemporaryDirectory() as root:
            target = Path(root) / "trials"

            def accept(source, blank, data):
                self.assertFalse(target.exists())
                plans.append(data)
                self.assertTrue(rc.same_solid(source, blank))
                self.assertAlmostEqual(data["retained_percent"], 100)
                # Preview tessellation must be isolated from export and replay.
                source.tessellate(.03)
                blank.tessellate(.03)
                return target

            result = rc.generate(self.shape, self.face, accept, width=90, snapshot=True, deltas="0")
            self.assertEqual(result["selected_face"], self.face)
            self.assertEqual(plans[0]["face"], result["face"])
            source = target / rc.SOURCE_STEP
            self.assertEqual(result["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            rc.apply(source, target, Path(root) / "applied", 1)

    def test_refusal_does_not_open_chooser(self):
        with patch.object(rc, "new_run", side_effect=AssertionError), self.assertRaises(rc.Refusal):
            rc.generate(self.shape, self.face, lambda *args: self.fail("Unexpected chooser"), width=2)
