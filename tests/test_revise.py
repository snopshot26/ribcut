"""Fresh trials for another revision, with real STEP import and export."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ribcut as rc


class Revisions(unittest.TestCase):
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
        root = Path(tmp.name)
        self.old, self.new = root / "previous.step", root / "changed.step"
        self.trials, self.out = root / "trials", root / "new"
        self.full = root / "full"
        self.plate().exportStep(str(self.old))

    @staticmethod
    def plate(*, twins=False, height=4, radius=2.1):
        v = rc.App.Vector
        body = rc.Part.makeBox(60, 30, 8, v(-30, -15, 0))
        for x in ((-12, 12) if twins else (-12,)):
            body = body.fuse(rc.Part.makeBox(4, 2, height, v(x+4, -1, 8)))
            body = body.cut(rc.Part.makeCylinder(radius, 10, v(x, 0, -1)))
        return rc.valid(body)

    def previous(self, **options):
        shape = rc.load_step(self.old)
        hole, = rc.candidates(shape)
        return rc.generate(shape, hole["face"], self.trials, source_hash=rc.digest(self.old), **options)

    def review(self, solid):
        solid.exportStep(str(self.new))
        return rc.revise(self.old, self.trials, self.new)

    def confirm(self, choice):
        return rc.revise(self.old, self.trials, self.new, self.out,
                         face=choice["face"], confirm=choice["confirm"])

    def test_reordered_faces_cli_and_apply(self):
        run = self.previous(apply=1, mode="radius", deltas="-.05,.05", auto_width=True,
                            max_retained=50, bed=(100, 100), gap=4)
        # Reverse the shell's face order while retaining exactly the same solid.
        rc.Part.makeSolid(rc.Part.makeShell(rc.load_step(self.old).Faces[::-1])).exportStep(str(self.new))
        args = [sys.executable, rc.__file__, "revise", self.old, self.trials, self.new]
        report = json.loads(subprocess.check_output(args))
        choice, = report["candidates"]
        self.assertFalse(self.out.exists())
        self.assertNotEqual(choice["face"], run["face"])
        self.assertTrue(choice["same_local_solid"])
        with self.assertRaisesRegex(ValueError, "Source STEP hash"):
            rc.apply(self.new, self.trials, self.full, 2)
        self.assertFalse(self.full.exists())
        result = json.loads(subprocess.check_output(
            args + [self.out, "--face", str(choice["face"]), "--confirm", choice["confirm"]]))
        self.assertEqual(result["face"], choice["face"])
        self.assertEqual(result["revision"]["previous_manifest_sha256"], rc.digest(self.trials / "manifest.json"))
        self.assertEqual(result["source_sha256"], rc.digest(self.new))
        self.assertNotIn("full_part", result)
        self.assertEqual(result["plate"]["bed_mm"], [100, 100])
        self.assertEqual(result["plate"]["gap_mm"], 4)
        for key in ("input_mode", "input_deltas_mm", "auto_width", "max_retained_percent"):
            self.assertEqual(result[key], run[key])
        replay = rc.apply(self.new, self.out, self.full, 2)
        self.assertEqual(replay["max_retained_percent"], 50)
        hole, = rc.candidates(rc.load_step(self.full / "full-02.step"))
        self.assertAlmostEqual(hole["diameter_mm"], 4.3)

    def test_matching_twins_require_distinct_confirmation(self):
        self.previous(deltas=".1")
        report = self.review(self.plate(twins=True))
        self.assertTrue(report["ambiguous"])
        left, right = sorted(report["candidates"], key=lambda c: c["start_mm"][0])
        self.assertTrue(left["same_local_solid"] and right["same_local_solid"])
        self.assertNotEqual(left["confirm"], right["confirm"])
        for options in ({}, {"face": right["face"]}, {"face": right["face"], "confirm": left["confirm"]}):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "confirm"):
                rc.revise(self.old, self.trials, self.new, self.out, **options)
            self.assertFalse(self.out.exists())
        self.confirm(right)
        rc.apply(self.new, self.out, self.full, 1)
        holes = rc.candidates(rc.load_step(self.full / "full-01.step"))
        self.assertEqual({round(h["start_mm"][0]): round(h["diameter_mm"], 3) for h in holes},
                         {-12: 4.2, 12: 4.3})

    def test_single_identical_crop_can_belong_to_another_bore(self):
        v = rc.App.Vector
        stock = rc.Part.makeBox(90, 30, 12, v(-45, -15, 0))
        original = stock.cut(rc.Part.makeCylinder(2.1, 10, v(15, 0, 3)))
        original.exportStep(str(self.old))
        self.previous(width=16)
        # The original bore now opens on the opposite face. A new bore at
        # another position is the only one matching the old directed axis.
        updated = stock.cut(rc.Part.makeCylinder(2.1, 10, v(15, 0, 9), v(0, 0, -1)))
        updated = updated.cut(rc.Part.makeCylinder(2.1, 10, v(-18, 0, 3)))
        report = self.review(updated)
        choice, = report["candidates"]
        self.assertFalse(report["ambiguous"])
        self.assertTrue(choice["same_local_solid"])
        self.assertAlmostEqual(choice["shift_mm"][0], -33)
        self.assertIn("different bore", report["next"])
        with self.assertRaisesRegex(ValueError, "confirm"):
            rc.revise(self.old, self.trials, self.new, self.out)
        self.assertFalse(self.out.exists())

    def test_new_nominal_keeps_absolute_targets(self):
        self.previous(mode="radius", deltas="-.05,0,.05")
        item, = self.review(self.plate(radius=2.2))["candidates"]
        self.assertFalse(item["same_local_solid"])
        result = self.confirm(item)
        self.assertEqual(result["input_deltas_mm"], [-.15, -.1, -.05])
        self.assertTrue(rc.matches([v["diameter_mm"] for v in result["variants"]], [4.1, 4.2, 4.3], 1e-9))

    def test_rib_and_mirror_equal_volume_still_detected(self):
        self.previous(deltas="0", keep_box=[[-7, -.5, 10.5, -6, .5, 11]])
        mirror = self.plate().mirror(rc.App.Vector(), rc.App.Vector(1, 0, 0))
        for part, removed, added in ((self.plate(height=2), 16, 0), (mirror, 32, 32)):
            with self.subTest(removed=removed):
                item, = self.review(part)["candidates"]
                self.assertFalse(item["same_local_solid"])
                self.assertAlmostEqual(item["removed_mm3"], removed)
                self.assertAlmostEqual(item["added_mm3"], added)
                with self.assertRaisesRegex(rc.Refusal, "support_loss"):
                    self.confirm(item)
                self.assertFalse(self.out.exists())

    def test_move_support_and_repeat_search_with_insert(self):
        prior = self.previous(insert="cnc-m3x5.7", compensation=.08, insert_step=.05,
                              keep_box=[[-7, -.5, 10.5, -6, .5, 11]], search_retained=28)
        part = self.plate()
        part.translate(rc.App.Vector(6, 0, 0))
        item, = self.review(part)["candidates"]
        self.assertTrue(item["same_local_solid"])
        self.assertEqual(item["options"]["keep_box"], [[-1, -.5, 10.5, 0, .5, 11]])
        run = self.confirm(item)
        self.assertEqual(run["insert"], prior["insert"])
        self.assertEqual(run["width_search"]["requested_mm"], 24)
        self.assertEqual(run["width_search"]["limit_percent"], 28)
        self.assertEqual(run["width_mm"], 21)
        self.assertEqual(run["keep_box_mm"], item["options"]["keep_box"])

    def test_missing_stock_and_absent_or_reversed_bore(self):
        self.previous(deltas=".1")
        v = rc.App.Vector
        notch = rc.Part.makeBox(1, 1, 10, v(-9.8, -.5, -1))
        item, = self.review(self.plate().cut(notch))["candidates"]
        self.assertGreater(item["removed_mm3"], 0)
        with self.assertRaisesRegex(rc.Refusal, "insufficient_wall"):
            self.confirm(item)
        flipped = self.plate()
        flipped.rotate(v(), v(1, 0, 0), 180)
        for part in (flipped, rc.Part.makeBox(60, 30, 8)):
            with self.assertRaisesRegex(ValueError, "No comparable bore"):
                self.review(part)
        self.assertFalse(self.out.exists())

    def test_review_binds_both_sources_and_settings(self):
        self.previous(deltas="0")
        item, = self.review(self.plate(height=2))["candidates"]
        with self.assertRaisesRegex(ValueError, "changed STEP"):
            rc.revise(self.old, self.trials, self.old)
        with self.assertRaisesRegex(ValueError, "Source STEP hash"):
            rc.revise(self.new, self.trials, self.old)
        with self.assertRaisesRegex(ValueError, "outside"):
            rc.revise(self.old, self.trials, self.new, self.trials / "nested",
                      face=item["face"], confirm=item["confirm"])
        for path in (self.new, self.trials / "manifest.json"):
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            with self.assertRaisesRegex(ValueError, "confirmation"):
                self.confirm(item)
            path.write_bytes(original)
        self.assertFalse(self.out.exists())

    def test_maximum_is_enforced_again_and_labels_are_checked(self):
        run = self.previous(max_retained=35, deltas="0")
        shorter = self.plate().cut(rc.Part.makeBox(20, 30, 8, rc.App.Vector(10, -15, 0)))
        choice, = self.review(shorter)["candidates"]
        self.assertTrue(choice["same_local_solid"])
        with self.assertRaisesRegex(rc.Refusal, "retained_limit"):
            self.confirm(choice)
        run["variants"][0]["id"] = "02"
        (self.trials / "manifest.json").write_text(json.dumps(run))
        with self.assertRaisesRegex(ValueError, "trial numbers"):
            rc.revise(self.old, self.trials, self.new)
        self.assertFalse(self.out.exists())
