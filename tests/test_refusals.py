"""Exercise model refusals and unrelated failures through the same entry points."""

from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import ribcut as rc


ROOT = Path(rc.__file__).resolve().parent
BRACKET = ROOT / "examples/bracket.step"
with patch.object(sys, "path", [str(ROOT / "benchmarks"), *sys.path]):
    import corpus
    import mountings
    import mountings_cases
    import preview


class Failures(unittest.TestCase):
    def test_candidate_scan_does_not_hide_kernel_errors(self):
        shape = SimpleNamespace(Faces=[object()])
        error = ValueError("External cylinder")
        with patch.object(rc, "bore_record", side_effect=error), self.assertRaises(ValueError) as caught:
            list(rc.candidates(shape))
        self.assertIs(caught.exception, error)


class Refusals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                raise unittest.SkipTest("Requires FreeCAD Python bindings") from exc
            raise
        cls.bracket = rc.load_step(BRACKET)
        cls.face, = [h["face"] for h in rc.candidates(cls.bracket) if h["depth_mm"] > 10]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "trials"

    def check(self, error, code, face, attempted=()):
        self.assertEqual(error.code, code)
        self.assertEqual(error.face, face)
        self.assertEqual(len(error.attempted_mm), len(attempted))
        for actual, expected in zip(error.attempted_mm, attempted):
            self.assertAlmostEqual(actual, expected, places=9)
        self.assertIn(f"[{code}] Face{face}", str(error))
        self.assertTrue(error.action)
        self.assertIn(error.action, str(error))
        self.assertFalse(self.output.exists())

    def test_reduced_cases_match_plan_and_export(self):
        expected = {"step", "insufficient_wall", "unsupported_end", "disconnected_crop"}
        for name, shape in mountings_cases.cases():
            if name not in expected:
                continue
            expected.remove(name)
            face, = [h["face"] for h in rc.candidates(shape) if rc.matches(h["diameter_mm"], 4)]
            widths = (24, 21, 18, 15, 12, 9, 6, 4.92, 30, 36, 48) if name == "disconnected_crop" else ()
            for command, args in ((rc.plan, ()), (rc.generate, (self.output,))):
                with self.subTest(name=name, command=command.__name__):
                    with self.assertRaises(rc.Refusal) as caught:
                        command(shape, face, *args, auto_width=True)
                    self.check(caught.exception, name, face, widths)
        self.assertFalse(expected)

    def test_volume_guard_even_on_kernels_that_resize_correctly(self):
        # A faulty boolean returns the original solid after a requested enlargement.
        blank = SimpleNamespace(Volume=self.bracket.Volume, cut=lambda cutter: self.bracket.copy())
        with patch.object(rc, "crop", return_value=blank), self.assertRaises(rc.Refusal) as caught:
            rc.generate(self.bracket, self.face, self.output, deltas="0.1")
        self.check(caught.exception, "volume_mismatch", self.face, (24,))

    def test_snapshot_keeps_original_selection_and_actual_attempts(self):
        # Simulate a STEP reader that assigns a different face number.
        old_face = self.face + 1
        snapshot = (BRACKET.read_bytes(), self.bracket, self.face)
        with patch.object(rc, "snapshot_selection", return_value=snapshot), self.assertRaises(rc.Refusal) as caught:
            rc.generate(self.bracket, old_face, self.output, snapshot=True, width=2,
                        auto_width=True, max_retained=0.01)
        self.check(caught.exception, "retained_limit", old_face, (5.12,))

    def test_macro_selection_and_cli_show_the_same_refusal(self):
        face = next(i for i, f in enumerate(self.bracket.Faces, 1) if isinstance(f.Surface, rc.Part.Plane))
        result = subprocess.run([sys.executable, rc.__file__, "plan", BRACKET, "--face", str(face)],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        obj = SimpleNamespace(Shape=self.bracket, getParentGeoFeatureGroup=lambda: None)
        selection = SimpleNamespace(Object=obj, SubElementNames=[f"Face{face}"])
        gui = SimpleNamespace(getMainWindow=lambda: None,
                              Selection=SimpleNamespace(getSelectionEx=lambda: [selection]))
        boxes = Mock()
        pyside = SimpleNamespace(QtWidgets=SimpleNamespace(QMessageBox=boxes))
        with patch.dict(sys.modules, {"FreeCADGui": gui, "PySide": pyside}):
            runpy.run_path(str(ROOT / "RibCut.FCMacro"))
        boxes.warning.assert_called_once()
        warning = boxes.warning.call_args.args[-1]
        self.assertIn(f"[not_cylindrical] Face{face}", warning)
        self.assertEqual(result.stderr.strip(), f"RibCut error: {warning}")

    def test_batch_continues_after_refusal(self):
        paths = []
        for name, shape in mountings_cases.cases():
            if name in ("insufficient_wall", "mirror"):
                path = self.root / f"{name}.step"
                shape.exportStep(str(path))
                paths.append(path)
        rejected, success = [corpus.trial((path, True)) for path in paths]
        self.assertEqual(rejected["status"], "generate")
        self.assertIn("[insufficient_wall]", rejected["reason"])
        self.assertEqual(success["status"], "ok")

    def test_unexpected_exception_is_fatal_even_with_a_known_message(self):
        row = {"face": self.face}
        for error in (ValueError("Stepped or counterbored hole"),
                      RuntimeError("FreeCAD exception thrown (Error in reading STEP)")):
            for run in (lambda: corpus.trial((BRACKET, True)),
                        lambda: preview.measure(rc, BRACKET, row, True),
                        lambda: mountings.trial(BRACKET, row)):
                with patch.object(rc, "enough_wall", side_effect=error), self.assertRaises(type(error)) as caught:
                    run()
                self.assertIs(caught.exception, error)
                self.assertIn(type(error).__name__, rc.error_text(error))
