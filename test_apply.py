"""Apply a printed trial using only the original CLI run and source STEP."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ribcut as rc


EXAMPLES = Path(__file__).parent / "examples"
SOURCE = EXAMPLES / "bracket.step"
TRIALS = EXAMPLES / "trials"


class Apply(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "selected"
        self.run = self.root / "trials"
        self.manifest = self.run / "manifest.json"
        self.record = json.loads((TRIALS / "manifest.json").read_bytes())

    def require_cad(self):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                self.skipTest("Requires FreeCAD Python bindings")
            raise

    def reject(self, error, trial=3, source=SOURCE):
        self.manifest.write_text(json.dumps(self.record))
        with self.assertRaisesRegex(ValueError, error):
            rc.apply(source, self.run, self.out, trial)
        self.assertFalse(self.out.exists())

    def test_reject_wrong_source_ids_and_settings(self):
        self.run.mkdir()
        self.reject("Source STEP hash", source=TRIALS / "01.step")
        for trial in (0, 4, True):
            self.reject("existing trial", trial)
        for key, value, message in (
                ("source_sha256", None, "CLI run"), ("width_mm", True, "settings"),
                ("input_mode", "radius", "adjustment"), ("face", None, "settings")):
            with self.subTest(key=key):
                old = self.record[key]
                self.record[key] = value
                self.reject(message)
                self.record[key] = old
        chosen = self.record["variants"][2]
        for key, value in (("id", "01"), ("step", "../03.step"), ("stl", "02.stl")):
            old = chosen[key]
            chosen[key] = value
            self.reject("Expected trial 03")
            chosen[key] = old
        self.record["variants"][0]["id"] = "03"
        self.reject("Expected trial 01")

    def test_reject_changed_files(self):
        shutil.copytree(TRIALS, self.run)
        for ext in ("step", "stl"):
            path = self.run / ("03." + ext)
            path.write_bytes(path.read_bytes() + b"x")
            self.reject(ext.upper() + " hash mismatch")
            shutil.copyfile(TRIALS / path.name, path)

    def test_cli_bracket(self):
        self.require_cad()
        # Round-trip the active CAD build. Its STL tessellation may differ
        # from the prebuilt trial set that accompanies the online example.
        shape = rc.load_step(SOURCE)
        face, = [h["face"] for h in rc.candidates(shape) if h["depth_mm"] > 10]
        self.record = rc.generate(shape, face, self.run, source_hash=rc.digest(SOURCE))
        result = subprocess.run([sys.executable, rc.__file__, "apply", SOURCE, self.run,
                                 self.out, "--trial", "3"], capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        self.assertEqual(data, json.loads((self.out / "manifest.json").read_text()))
        self.assertEqual(data["selected_trial"], self.record["variants"][2])
        self.assertEqual(data["source_sha256"], rc.digest(SOURCE))
        self.assertEqual(data["trials_manifest_sha256"], rc.digest(self.manifest))
        self.assertEqual({p.name for p in self.out.iterdir()}, {"manifest.json", "full-03.step", "full-03.stl"})
        for ext in ("step", "stl"):
            self.assertEqual(data["full_part"][ext + "_sha256"], rc.digest(self.out / ("full-03." + ext)))
        part = rc.load_step(self.out / "full-03.step")
        self.assertEqual(sorted(round(h["diameter_mm"], 3) for h in rc.candidates(part)), [4.3, 5, 5, 5, 5])
        with self.assertRaisesRegex(ValueError, "already exists"):
            rc.apply(SOURCE, self.run, self.out, 3)
        self.assertEqual(data, json.loads((self.out / "manifest.json").read_text()))

    def test_rotated_equal_diameter_holes_and_stale_face(self):
        self.require_cad()
        shape = rc.load_step(SOURCE)
        shape.rotate(rc.App.Vector(), rc.App.Vector(0, 1, 0), 90)
        source = self.root / "turned.step"
        shape.exportStep(str(source))
        shape = rc.load_step(source)
        holes = [h for h in rc.candidates(shape) if h["depth_mm"] < 4]
        self.record = rc.generate(shape, holes[0]["face"], self.run, 11, "0,-.05", "radius",
                                  source_hash=rc.digest(source))
        self.record["face"] = holes[1]["face"]
        self.manifest.write_text(json.dumps(self.record))
        data = rc.apply(source, self.run, self.out, 2)
        self.assertEqual(data["recorded_face"], holes[1]["face"])
        self.assertEqual(data["face"], holes[0]["face"])
        self.assertAlmostEqual(data["selected_trial"]["delta_mm"], -.1)
        full = rc.load_step(self.out / "full-02.step")
        resized, = [h for h in rc.candidates(full) if round(h["diameter_mm"], 3) == 4.9]
        self.assertTrue(rc.matches(resized["start_mm"], holes[0]["start_mm"]))

    def test_source_replaced_after_read(self):
        original = self.root / "drawing.step"
        original.write_bytes(b"revision A")
        snapshot = rc.read_step_snapshot(original)
        original.write_bytes(b"revision B")
        with patch.object(rc, "load_step", side_effect=lambda p: p.read_bytes()) as load:
            self.assertEqual(rc.import_step_snapshot(snapshot), b"revision A")
        self.assertFalse(load.call_args.args[0].exists())

    def test_no_unique_match(self):
        with patch.object(rc, "candidates", return_value=[self.record, self.record]):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                rc.resolve_bore(None, self.record)
        with patch.object(rc, "candidates", return_value=[self.record]):
            for change in (dict(axis=[0, 0, -1]), dict(start_mm=[.0001, 0, 2]),
                           dict(depth_mm=12.9999), dict(diameter_mm=4.2001)):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "exactly one"):
                    rc.resolve_bore(None, dict(self.record, **change))

    def test_reject_rehashed_replacements_and_crop_drift(self):
        self.require_cad()
        shape = rc.load_step(SOURCE)
        face, = [h["face"] for h in rc.candidates(shape) if h["depth_mm"] > 10]
        self.record = rc.generate(shape, face, self.run, source_hash=rc.digest(SOURCE))
        chosen = self.record["variants"][2]
        for ext in ("step", "stl"):
            path = self.run / ("03." + ext)
            original = path.read_bytes()
            shutil.copyfile(self.run / ("01." + ext), path)
            chosen[ext + "_sha256"] = rc.digest(path)
            self.reject(ext.upper() + " .*reconstructed coupon")
            path.write_bytes(original)
            chosen[ext + "_sha256"] = rc.digest(path)
        self.record["width_mm"] = 23
        self.reject("STEP geometry")
