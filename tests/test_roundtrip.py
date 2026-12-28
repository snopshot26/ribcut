"""STEP identity must survive the last write before an output directory appears."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


SOURCE = Path(__file__).resolve().parents[1] / "examples" / "bracket.step"
RIB = [8, -1, 3.1, 9, 1, 7]


class RoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.source = rc.load_step(SOURCE)
        cls.face, = [h["face"] for h in rc.candidates(cls.source) if h["depth_mm"] > 10]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    @staticmethod
    def shifted_export(bad):
        export = rc.export

        def shift(shape, folder, name):
            item = export(shape, folder, name)
            if name == bad:
                moved = shape.copy()
                moved.translate(rc.App.Vector(0.01, 0, 0))
                step = folder / item["step"]
                moved.exportStep(str(step))
                item["step_sha256"] = rc.digest(step)
            return item
        return patch.object(rc, "export", side_effect=shift)

    def test_no_partial_trials_or_inline_full_part(self):
        for bad in ("02", "full-02"):
            with self.subTest(bad=bad), self.shifted_export(bad):
                with self.assertRaisesRegex(rc.Refusal, "step_roundtrip"):
                    rc.generate(self.source, self.face, self.root / "trials", apply=2,
                                keep_box=[RIB], bed=[200, 200])
                self.assertEqual(list(self.root.iterdir()), [])

    def test_no_partial_replay(self):
        folder = self.root / "run"
        rc.generate(self.source, self.face, folder, source_hash=rc.digest(SOURCE))
        with self.shifted_export("full-01"):
            with self.assertRaisesRegex(rc.Refusal, "step_roundtrip"):
                rc.apply(SOURCE, folder, self.root / "full", 1)
        self.assertEqual(list(self.root.iterdir()), [folder])

    def test_partition_checks_each_half_and_their_sum(self):
        start, axis, *_ = rc.bore(rc.selected_wall(self.source, self.face))
        self.assertTrue(rc.same_halves(self.source, self.source.copy(), start, axis))
        moved = self.source.copy()
        moved.translate(rc.App.Vector(0.01, 0, 0))
        self.assertFalse(rc.same_halves(self.source, moved, start, axis))
        # Empty or incomplete cuts cannot prove equality.
        self.assertFalse(rc.same_halves(self.source, self.source.copy(),
                                        start + axis * 1000, axis))

    def test_mismatch_cannot_fall_back(self):
        start, axis, *_ = rc.bore(rc.selected_wall(self.source, self.face))
        larger = self.source.fuse(rc.Part.makeBox(2, 2, 2, rc.App.Vector(0, 0, 30)))
        moved = self.source.copy()
        moved.translate(rc.App.Vector(0.25, 0, 0))
        with patch.object(rc, "same_halves", side_effect=AssertionError):
            for edited in (larger, moved):
                self.assertFalse(rc.same_solid(self.source, edited, (start, axis)))
