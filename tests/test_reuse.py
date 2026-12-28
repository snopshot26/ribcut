"""Verify the mesh hand-off within one three-coupon run."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


class LocalMesh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = Path(rc.__file__).resolve().parent / "examples" / "bracket.step"
        self.part = rc.load_step(self.path)
        self.face, = [h["face"] for h in rc.candidates(self.part) if h["depth_mm"] > 10]

    def test_user_mesh_and_trial_order_do_not_change_export(self):
        # Full-part generation keeps the independent per-coupon mesh path.
        source = rc.digest(self.path)
        reference = rc.generate(rc.load_step(self.path), self.face, self.root / "ref",
                                apply=2, source_hash=source)
        expected = {v["delta_mm"]: v["stl_sha256"] for v in reference["variants"]}
        self.part.tessellate(0.31)
        before = self.part.exportBrepToString()
        for i, deltas in enumerate(("0,.1,-.1", "-.1,0,.1", ".1,-.1,0")):
            with self.subTest(deltas=deltas):
                folder = self.root / f"run-{i}"
                data = rc.generate(self.part, self.face, folder, deltas=deltas,
                                   source_hash=source, bed=rc.DEFAULT_BED)
                rc.check_labels(data)
                self.assertEqual(self.part.exportBrepToString(), before)
                self.assertEqual([v["delta_mm"] for v in data["variants"]],
                                 list(map(float, deltas.split(","))))
                for number, variant in enumerate(data["variants"], 1):
                    self.assertEqual(variant["id"], f"{number:02d}")
                    self.assertEqual(rc.digest(folder / variant["stl"]), expected[variant["delta_mm"]])
                    self.assertEqual(rc.digest(folder / variant["step"]), variant["step_sha256"])
                # Each selection rebuilds the trial independently from the source.
                rc.apply(self.path, folder, self.root / f"body-{i}", i+1)
        self.assertEqual(rc.digest(self.path), source)

    def test_no_reuse_without_a_nominal_three_trial_series(self):
        for i, deltas in enumerate(("0", "0,.1", ".1,.2,.3", "0,.1,.2,.3")):
            with self.subTest(deltas=deltas), patch.object(rc, "resize", wraps=rc.resize) as resize:
                data = rc.generate(self.part, self.face, self.root / str(i), deltas=deltas)
                self.assertEqual(len(data["variants"]), len(deltas.split(",")))
                self.assertFalse(any(call.kwargs.get("reuse") for call in resize.call_args_list))

    def test_failure_after_nominal_leaves_no_result(self):
        before = self.part.exportBrepToString()
        export = rc.export
        writes = []

        def interrupted(shape, folder, name):
            value = export(shape, folder, name)
            writes.append(name)
            if len(writes) == 2:
                raise OSError("interrupted staging")
            return value

        with patch.object(rc, "export", interrupted), self.assertRaisesRegex(OSError, "staging"):
            rc.generate(self.part, self.face, self.root / "partial")
        self.assertEqual(writes, ["02", "01"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.part.exportBrepToString(), before)
