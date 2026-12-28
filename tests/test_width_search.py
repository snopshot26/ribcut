"""Opt-in constrained crop selection, export and replay."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc
import test_auto_width


BRACKET = Path(rc.__file__).resolve().parent / "examples/bracket.step"
RIB = [8, -1, 3.1, 9, 1, 7]
BASE = [-4, -2, 0.5, -3, 0, 1]


class Options(unittest.TestCase):
    def test_arguments_before_loading_cad(self):
        for options in (
            dict(search_retained=10),
            dict(search_retained=0, keep_box=[RIB]),
            dict(search_retained=True, keep_box=[RIB]),
            dict(search_retained=float("nan"), keep_box=[RIB]),
            dict(search_retained=10, auto_width=True, keep_box=[RIB]),
            dict(keep_box=[]),
            dict(keep_box=[RIB, [1, 2, 3, 1, 4, 5]]),
            dict(keep_box=[[1, 2, 3, 4, 5, float("inf")]]),
            dict(keep_box=[[0, 0, 0, 0.001, 0.001, 0.001]]),
        ):
            with self.subTest(options=options), patch.object(rc, "cad", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    rc.plan(None, 1, **options)
        with self.assertRaisesRegex(ValueError, "max-retained"):
            rc.generate(None, 1, None, keep_box=[BASE], max_retained=20, search_retained=20)

    def test_decimal_tie(self):
        self.assertEqual(rc.search_widths(23.2, 2, None)[:4], [23.2, 20.3, 17.4, 29.])


class WidthSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.shape = rc.load_step(BRACKET)
        cls.face, = [h["face"] for h in rc.candidates(cls.shape) if h["depth_mm"] > 10]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "trials"

    def test_cli_plan_generate_plate_apply(self):
        options = ["--face", str(self.face), "--search-retained", "20",
                   "--keep-box", *map(str, RIB), "--keep-box", *map(str, BASE)]

        def cli(command, *args):
            return json.loads(subprocess.check_output(
                [sys.executable, rc.__file__, command, BRACKET, *args, *options], cwd=self.root))

        plan = cli("plan")
        self.assertEqual(list(self.root.iterdir()), [])
        run = cli("generate", self.out, "--apply", "2", "--plate")
        self.assertEqual(run["width_mm"], 21)
        self.assertNotIn("auto_width", run)
        self.assertEqual(run["width_search"], plan["width_search"])
        self.assertIn("resize", plan["checked"])
        self.assertEqual(plan["unchecked"], ["step_roundtrip", "mesh", "printer_fit"])
        search = run["width_search"]
        self.assertEqual(search["attempted_mm"], [24, 21])
        self.assertEqual(search["rejected"][0]["code"], "retained_limit")
        self.assertTrue(search["rejected"][0]["action"])
        self.assertAlmostEqual(search["retained_percent"], plan["retained_percent"])
        self.assertLess(search["retained_percent"], search["limit_percent"])
        self.assertEqual(run["keep_box_mm"], [RIB, BASE])
        for trial in run["variants"] + [run["full_part"]]:
            shape = rc.load_step(self.out / trial["step"])
            for box in (RIB, BASE):
                patch_solid = rc.support_solid(box)
                self.assertFalse(patch_solid.cut(shape).Solids)
        with patch.object(rc, "protected_crop", wraps=rc.protected_crop) as crop:
            replay = rc.apply(BRACKET, self.out, self.root / "full", 3)
            self.assertIsNone(crop.call_args.args[-1])
        plate = rc.plate(self.out, self.root / "plate")
        for record in (plate, replay):
            self.assertEqual(record["width_search"], search)
            self.assertEqual(record["keep_box_mm"], [RIB, BASE])
        for key, invalid in (("limit_percent", 1), ("attempted_mm", [24, 18]),
                             ("rejected", []), ("requested_mm", True)):
            bad = deepcopy(run)
            bad["width_search"][key] = invalid
            with self.subTest(key=key), self.assertRaises(ValueError):
                rc.check_labels(bad)
        bad = deepcopy(run)
        bad["keep_box_mm"][0] = [11, -1, 0, 12, 1, 1]
        (self.out / "manifest.json").write_text(json.dumps(bad))
        with self.assertRaisesRegex(rc.Refusal, "support_loss"):
            rc.apply(BRACKET, self.out, self.root / "wrong", 3)
        self.assertFalse((self.root / "wrong").exists())

    def test_tied_connected_candidates_prefer_narrower(self):
        # 24 and 21 disconnect the second arm. Both 18 and 30 are connected.
        solid, face = test_auto_width.AutoWidth.fork(bridge=13)
        for width in (18, 30):
            rc.plan(solid, face, width, keep_box=[BASE])
        result = rc.plan(solid, face, 24, search_retained=100, keep_box=[BASE])
        search = result["width_search"]
        self.assertEqual(search["attempted_mm"], [24, 21, 18])
        self.assertEqual([r["code"] for r in search["rejected"]], ["disconnected_crop"]*2)
        self.assertEqual(result["width_mm"], 18)

    def test_boundary_and_invalid_start(self):
        limit = rc.plan(self.shape, self.face)["retained_percent"]
        plan = rc.plan(self.shape, self.face, search_retained=limit, keep_box=[RIB])
        self.assertEqual(plan["width_search"]["attempted_mm"], [24])
        narrow = rc.plan(self.shape, self.face, 3, search_retained=100, keep_box=[[1, 0, 0, 2, 1, 1]])
        self.assertEqual(narrow["width_search"]["rejected"][0]["code"], "narrow_crop")
        self.assertAlmostEqual(narrow["width_mm"], 5.12)

    def test_no_solution_or_silent_loss(self):
        with self.assertRaises(rc.Refusal) as caught:
            rc.generate(self.shape, self.face, self.out, keep_box=[BASE, RIB], search_retained=10)
        error = caught.exception
        self.assertEqual(error.code, "no_acceptable_width")
        self.assertEqual(error.face, self.face)
        self.assertIn("10%", str(error))
        self.assertEqual(list(error.attempted_mm), [r["width_mm"] for r in error.rejected])
        self.assertTrue({"support_loss", "retained_limit"} <= {r["code"] for r in error.rejected})
        self.assertFalse(self.out.exists())
        with self.assertRaisesRegex(rc.Refusal, "box 2.*blank"):
            rc.plan(self.shape, self.face, 12, keep_box=[BASE, RIB])
        with self.assertRaisesRegex(rc.Refusal, "box 1.*source"):
            rc.plan(self.shape, self.face, keep_box=[[0, 0, 4, 1, 1, 6]], search_retained=100)

    def test_resize_cannot_eat_support(self):
        # The box belongs to the original wall, but a larger bore removes it.
        boxes = [[2.11, 0, 4, 2.14, .01, 6]]
        rc.plan(self.shape, self.face, keep_box=boxes, deltas=".1")
        with self.assertRaisesRegex(rc.Refusal, "support_loss.*resized coupon"):
            rc.generate(self.shape, self.face, self.out, keep_box=boxes, deltas=".1")
        self.assertFalse(self.out.exists())
        with self.assertRaises(rc.Refusal) as caught:
            rc.plan(self.shape, self.face, keep_box=boxes, search_retained=24, deltas=".1")
        self.assertEqual(caught.exception.rejected[0]["code"], "support_loss")

    def test_insert_and_legacy_guards(self):
        profile = "cnc-m3x5.7"
        result = rc.plan(self.shape, self.face, 7, insert=profile, keep_box=[BASE], search_retained=100)
        self.assertTrue(result["insert"]["wall_checked"])
        self.assertIn("insert_walls", result["checked"])
        self.assertGreaterEqual(result["width_mm"], 7.8)
        with self.assertRaisesRegex(rc.Refusal, "insufficient_wall"):
            rc.plan(self.shape, self.face, keep_box=[BASE], search_retained=100, deltas="6")
        with patch.object(rc, "resize_trial", side_effect=AssertionError):
            with self.assertRaisesRegex(rc.Refusal, "retained_limit"):
                rc.generate(self.shape, self.face, self.out, keep_box=[RIB], max_retained=20)

    def test_kernel_errors_never_trigger_retry(self):
        with patch.object(rc, "crop", side_effect=ValueError("CAD failure")) as crop:
            with self.assertRaisesRegex(ValueError, "CAD failure"):
                rc.plan(self.shape, self.face, keep_box=[RIB], search_retained=20)
            crop.assert_called_once()
