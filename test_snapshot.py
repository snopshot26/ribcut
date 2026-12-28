"""Exercise opt-in desktop snapshots with FreeCAD and the CLI replay engine."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import ribcut as rc


HERE = Path(__file__).resolve().parent


class DesktopSnapshot(unittest.TestCase):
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
        self.run = self.root / "RibCut"
        self.source = self.run / "source.step"
        self.shape = rc.load_step(HERE / "examples/bracket.step")
        self.face = next(h["face"] for h in rc.candidates(self.shape) if h["depth_mm"] > 10)

    def test_snapshot_rejects_detached_geometry(self):
        point = rc.App.Vector(70, 70, 70)
        edge = rc.Part.makeLine(point, rc.App.Vector(0, 70, 70))
        for extra in (edge, rc.Part.Vertex(point)):
            compound = rc.Part.Compound([self.shape, extra])
            with self.assertRaisesRegex(ValueError, "extra edges or vertices"):
                rc.generate(compound, self.face, self.run, snapshot=True)
            self.assertFalse(self.run.exists())

    def test_reordered_snapshot_and_cli_apply(self):
        v = rc.App.Vector
        self.shape.rotate(v(), v(0, 1, 0), 90)
        self.shape.translate(v(3, 7, -2))
        wall = next(h for h in rc.candidates(self.shape) if h["depth_mm"] < 4)
        # Simulate a STEP writer emitting the shell faces in a different order.
        reordered = rc.Part.makeSolid(rc.Part.makeShell(self.shape.Faces[::-1]))
        path = self.root / "reordered.step"
        reordered.exportStep(str(path))
        raw = path.read_bytes()
        with patch.object(rc, "read_step_snapshot", return_value=raw):
            record = rc.generate(self.shape, wall["face"], self.run, 11, "0,-.05", "radius",
                                 snapshot=True, bed=rc.DEFAULT_BED)
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertEqual(record["source_step"], self.source.name)
        self.assertEqual(record["source_sha256"], rc.digest(self.source))
        self.assertEqual(record["selected_face"], wall["face"])
        self.assertNotEqual(record["face"], wall["face"])
        self.assertTrue(rc.matches(record["start_mm"], wall["start_mm"]))
        self.assertTrue((self.run / "plate.3mf").is_file())
        out = self.root / "chosen"
        subprocess.run([sys.executable, rc.__file__, "apply", self.source, self.run,
                        out, "--trial", "2"], check=True, capture_output=True)
        full = rc.load_step(out / "full-02.step")
        resized, = [h for h in rc.candidates(full) if round(h["diameter_mm"], 3) == 4.9]
        self.assertTrue(rc.matches(resized["start_mm"], wall["start_mm"]))
        self.assertTrue(rc.matches(resized["axis"], wall["axis"]))
        self.assertEqual(self.source.read_bytes(), raw)

    def macro_apply(self, parent):
        gui, pyside = Mock(), Mock()
        gui.Selection.getSelectionEx.return_value = []
        qt = pyside.QtWidgets
        qt.QFileDialog.getExistingDirectory.side_effect = [str(self.run), str(parent)]
        qt.QInputDialog.getItem.side_effect = lambda *args: (args[3][2], True)
        with patch.dict(sys.modules, FreeCADGui=gui, PySide=pyside):
            runpy.run_path(str(HERE / "RibCut.FCMacro"))
        return qt

    def test_no_selection_macro_apply(self):
        rc.generate(self.shape, self.face, self.run, snapshot=True)
        existing = self.root / "RibCut-adjusted"
        existing.mkdir()
        qt = self.macro_apply(self.root)
        qt.QMessageBox.warning.assert_not_called()
        qt.QMessageBox.information.assert_called_once()
        self.assertEqual(list(existing.iterdir()), [])
        data = json.loads((self.root / "RibCut-adjusted-2/manifest.json").read_bytes())
        self.assertEqual(data["selected_trial"]["id"], "03")
        self.assertEqual(data["source_sha256"], rc.digest(self.source))

    def test_macro_cancel_or_denied_save_leaves_no_partial_output(self):
        rc.generate(self.shape, self.face, self.run, snapshot=True)
        parent = self.root / "Prüfung β"
        existing = parent / "RibCut-adjusted"
        existing.mkdir(parents=True)
        (existing / "keep.txt").write_bytes(b"previous run")

        def contents():
            return {p: rc.digest(p) if p.is_file() else None for p in self.root.rglob("*")}

        before = contents()
        qt = self.macro_apply("")
        qt.QMessageBox.warning.assert_not_called()
        qt.QMessageBox.information.assert_not_called()
        self.assertEqual(contents(), before)

        # Deny the final move after STEP, STL and manifest have been written.
        # This also works for privileged test runners that ignore chmod.
        with patch.object(Path, "rename", side_effect=PermissionError("read-only destination")) as move:
            qt = self.macro_apply(parent)
        move.assert_called_once_with(parent / "RibCut-adjusted-2")
        qt.QMessageBox.information.assert_not_called()
        qt.QMessageBox.warning.assert_called_once()
        self.assertIn("read-only destination", qt.QMessageBox.warning.call_args.args[2])
        self.assertEqual(contents(), before)

    def test_reject_changed_files(self):
        rc.generate(self.shape, self.face, self.run, deltas=".1", snapshot=True)
        output = self.root / "chosen"
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            rc.apply(self.source, self.run, output, 1, expected_manifest_hash="stale")
        self.source.write_bytes(self.source.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "Source STEP hash"):
            rc.apply(self.source, self.run, output, 1)
        self.assertFalse(output.exists())

    def test_reject_equal_volume_different_geometry(self):
        # The selected wall is unchanged, only a distant mounting hole moves.
        v, cylinder = rc.App.Vector, rc.Part.makeCylinder
        changed = self.shape.fuse(cylinder(2.6, 3, v(-25, -15, 0)))
        changed = changed.cut(cylinder(2.5, 5, v(-18, -15, -1))).removeSplitter()
        self.assertAlmostEqual(self.shape.Volume, changed.Volume)
        with patch.object(rc, "import_step_snapshot", return_value=rc.valid(changed)):
            with self.assertRaisesRegex(ValueError, "Source STEP geometry"):
                rc.generate(self.shape, self.face, self.run, snapshot=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_reject_ambiguous_or_missing_wall(self):
        holes = list(rc.candidates(self.shape))
        for candidates in (holes * 2, []):
            with patch.object(rc, "candidates", return_value=candidates):
                with self.assertRaisesRegex(ValueError, "exactly one bore"):
                    rc.generate(self.shape, self.face, self.run, snapshot=True)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_late_failure_cleanup_and_opt_out(self):
        with self.assertRaisesRegex(ValueError, "bed width"):
            rc.generate(self.shape, self.face, self.run, deltas="0", bed=(1, 1), snapshot=True)
        self.assertEqual(list(self.root.iterdir()), [])
        data = rc.generate(self.shape, self.face, self.run, deltas="0")
        self.assertIsNone(data["source_sha256"])
        self.assertNotIn("source_step", data)
        self.assertFalse(self.source.exists())
        with self.assertRaisesRegex(ValueError, "already exists"):
            rc.generate(self.shape, self.face, self.run, snapshot=True)
        self.assertFalse(self.source.exists())
        self.assertEqual(data, json.loads((self.run / "manifest.json").read_bytes()))
