"""Read 3MF packages independently and compare the placed meshes with their source trials."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import ribcut as rc


TRIALS = Path(__file__).parent / "examples" / "trials"
CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"


class Plate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "plate"

    def check_package(self, source, output):
        plate = json.loads((output / "manifest.json").read_text())["plate"]
        trials = json.loads((source / "manifest.json").read_text())["variants"]
        path = output / plate["file"]
        self.assertEqual(plate["sha256"], rc.digest(path))
        with ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            types = ET.fromstring(archive.read("[Content_Types].xml"))
            self.assertEqual({t.get("Extension"): t.get("ContentType") for t in types}, {
                "rels": "application/vnd.openxmlformats-package.relationships+xml",
                "model": "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"})
            rel, = ET.fromstring(archive.read("_rels/.rels"))
            self.assertEqual(rel.get("Type"), "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel")
            model = ET.fromstring(archive.read(rel.get("Target").lstrip("/")))
        self.assertEqual(model.tag, CORE + "model")
        self.assertEqual(model.get("unit"), "millimeter")
        objects = model.findall(f"{CORE}resources/{CORE}object")
        items = model.findall(f"{CORE}build/{CORE}item")
        for group in objects, items, plate["objects"]:
            self.assertEqual(len(group), len(trials))
        boxes = []
        for trial, obj, item, info in zip(trials, objects, items, plate["objects"]):
            self.assertEqual(info["id"], trial["id"])
            self.assertEqual(info["object_id"], int(trial["id"]))
            self.assertEqual(obj.get("id"), str(info["object_id"]))
            self.assertEqual(item.get("objectid"), obj.get("id"))
            self.assertEqual(obj.get("name"), info["name"])
            self.assertEqual(info["name"], f"Trial {trial['id']} · Ø{trial['diameter_mm']:g} mm")
            self.assertEqual(info["stl_sha256"], trial["stl_sha256"])
            mesh = obj.find(CORE + "mesh")
            points = [tuple(float(v.get(k)) for k in "xyz") for v in mesh.find(CORE + "vertices")]
            self.assertEqual(len(points), len(set(points)))
            triangles = mesh.find(CORE + "triangles")
            raw = (source / trial["stl"]).read_bytes()
            self.assertEqual(len(triangles), struct.unpack_from("<I", raw, 80)[0])
            # Exact coordinates and triangle order, including winding.
            for n, tri in enumerate(triangles):
                corners = [points[int(tri.get(k))] for k in ("v1", "v2", "v3")]
                self.assertEqual(sum(corners, ()), struct.unpack_from("<9f", raw, 96 + n*50))
            matrix = list(map(float, item.get("transform").split()))
            self.assertEqual(matrix[:9], [1, 0, 0, 0, 1, 0, 0, 0, 1])
            self.assertEqual(matrix[9:], info["translation_mm"])
            low = [min(axis)+d for axis, d in zip(zip(*points), matrix[9:])]
            high = [max(axis)+d for axis, d in zip(zip(*points), matrix[9:])]
            self.assertEqual(low[2], 0.)
            for i in range(3):
                self.assertAlmostEqual(low[i], info["minimum_mm"][i])
                self.assertAlmostEqual(high[i]-low[i], info["size_mm"][i])
            for i, limit in enumerate(plate["bed_mm"]):
                self.assertGreaterEqual(low[i], 0.)
                self.assertLessEqual(high[i], limit)
            for a, b in boxes:
                self.assertTrue(any(max(low[i]-b[i], a[i]-high[i]) >= plate["gap_mm"]-1e-9
                                    for i in range(2)))
            boxes.append((low, high))
        return plate

    def test_existing_run_cli(self):
        result = subprocess.run([sys.executable, rc.__file__, "plate", TRIALS, self.output],
                                text=True, capture_output=True, check=True)
        data = json.loads(result.stdout)
        self.assertEqual(data["trials_manifest_sha256"], rc.digest(TRIALS / "manifest.json"))
        plate = self.check_package(TRIALS, self.output)
        self.assertEqual(plate["footprint_mm"], [82, 24])
        self.assertEqual(plate["objects"][0]["minimum_mm"], [69, 98, 0])
        self.assertEqual(data, rc.plate(TRIALS, self.root / "repeat"))
        with self.assertRaisesRegex(ValueError, "already exists"):
            rc.plate(TRIALS, self.output)
        self.assertEqual(plate["sha256"], rc.digest(self.output / "plate.3mf"))

    def test_exact_fit_wrap(self):
        rc.plate(TRIALS, self.output, (50, 50), gap=2)
        plate = self.check_package(TRIALS, self.output)
        self.assertEqual([p["minimum_mm"] for p in plate["objects"]],
                         [[0, 0, 0], [26, 0, 0], [0, 26, 0]])

    def test_dimensions_and_fit(self):
        for bed, gap in [((0, 100), 1), ((100, -1), 1), ((float("nan"), 100), 1),
                         ((100, float("inf")), 1), ((24, 24), 2), ((23, 500), 1),
                         ((100, 100), 0), ((100, 100), -1), ((100, 100), float("nan")),
                         ((100, 100), float("inf")), ((100, 100), 0.00002), ((49.99, 50), 2)]:
            with self.subTest(bed=bed, gap=gap), self.assertRaises(ValueError):
                rc.plate(TRIALS, self.output, bed, gap)
            self.assertFalse(self.output.exists())

    def test_invalid_manifest(self):
        data = json.loads((TRIALS / "manifest.json").read_text())
        trial = data["variants"][0]
        for variants in ([], [trial, trial], [dict(trial, diameter_mm=-1)], [dict(trial, id="02")],
                         [dict(trial, stl="../01.stl")], [None]):
            data["variants"] = variants
            data["input_deltas_mm"] = [-0.1] * len(variants)
            (self.root / "manifest.json").write_text(json.dumps(data))
            (self.root / "01.stl").write_bytes((TRIALS / "01.stl").read_bytes())
            with self.subTest(variants=variants), self.assertRaises(ValueError):
                rc.plate(self.root, self.output)
            self.assertFalse(self.output.exists())

    def test_diameter_label_cross_check(self):
        data = json.loads((TRIALS / "manifest.json").read_text())
        for change in (dict(diameter_mm=4.3), dict(delta_mm=0.1), dict(delta_mm=True)):
            trial = dict(data["variants"][0], **change)
            manifest = dict(data, variants=[trial, *data["variants"][1:]])
            with self.subTest(change=change), self.assertRaises(ValueError):
                rc.check_labels(manifest)
        rc.check_labels(dict(data, input_mode="radius", input_deltas_mm=[-0.05, 0, 0.05]))
        for changes in (dict(input_mode="radius"), dict(schema=True),
                        dict(input_deltas_mm=[-0.1]), dict(input_deltas_mm=[True, 0, 0.1])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rc.check_labels(dict(data, **changes))

    def test_corrupt_mesh(self):
        data = json.loads((TRIALS / "manifest.json").read_text())
        data["variants"] = data["variants"][:1]
        data["input_deltas_mm"] = data["input_deltas_mm"][:1]
        path = self.root / "01.stl"
        raw = (TRIALS / "01.stl").read_bytes()
        opened = raw[:80] + struct.pack("<I", (len(raw)-84)//50-1) + raw[84:-50]
        extra = raw[:80] + struct.pack("<I", (len(raw)-84)//50+2) + raw[84:]
        for winding in [(10, 20, 30), (30, 20, 10)]:
            extra += struct.pack("<12x9f2x", *(v for x in winding for v in (x, x*x, -10)))
        for error, blob in [("duplicate faces", extra), ("hash mismatch", raw[:-1]), ("binary STL", raw[:-1]),
                            ("Open mesh", opened), ("Degenerate", raw[:96]+raw[108:120]+raw[108:]),
                            ("Non-finite", raw[:96]+struct.pack("<f", float("nan"))+raw[100:]),
                            ("winding", raw[:96]+raw[108:120]+raw[96:108]+raw[120:])]:
            path.write_bytes(blob)
            if error != "hash mismatch":
                data["variants"][0]["stl_sha256"] = rc.digest(path)
            (self.root / "manifest.json").write_text(json.dumps(data))
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                rc.plate(self.root, self.output)
            self.assertFalse(self.output.exists())

    def test_generate_rotated(self):
        try:
            rc.cad()
        except ModuleNotFoundError as exc:
            if exc.name == "FreeCAD":
                self.skipTest("Requires FreeCAD Python bindings")
            raise
        shape = rc.load_step(TRIALS.parent / "bracket.step")
        shape.rotate(rc.App.Vector(), rc.App.Vector(0, 1, 0), 90)
        shape.translate(rc.App.Vector(-7, 17, -9))
        face = next(h["face"] for h in rc.candidates(shape) if h["depth_mm"] > 10)
        with self.assertRaisesRegex(ValueError, "bed"):
            rc.generate(shape, face, self.output, bed=(12, 24), deltas="0")
        self.assertFalse(self.output.exists())
        rc.generate(shape, face, self.output, apply=3, bed=(40, 60), gap=5)
        plate = self.check_package(self.output, self.output)
        self.assertEqual(plate["footprint_mm"], [35, 53])
        self.assertEqual(plate["objects"][0]["translation_mm"][2], 21)
        self.assertTrue((self.output / "full-03.step").is_file())
        self.assertTrue((self.output / "full-03.stl").is_file())
