"""Rebuild the enclosure series and audit their imports with PrusaSlicer 2.9.6."""

import argparse
import csv
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

import fetch
import roundtrip

PROFILE = fetch.HERE / "estimate.ini"
EPS = 0.001  # mm
FIELDS = (
    "case kind file diameter_mm full_check sha256 manifold_objects facets "
    "min_x min_y min_z size_x size_y size_z gap_mm max_error_mm "
    "estimated_filament_mm estimated_seconds"
).split()


def triangles(path):
    raw = path.read_bytes()
    if len(raw) <= 84 or len(raw) != 84 + 50 * struct.unpack_from("<I", raw, 80)[0]:
        raise ValueError("Expected binary STL")
    faces = list(struct.iter_unpack("<12x9f2x", memoryview(raw)[84:]))
    if not all(math.isfinite(x) for face in faces for x in face):
        raise ValueError("Non-finite vertex")
    return faces


def bounds(faces):
    # Use all three corners, including those never first in a triangle.
    axes = [[x for face in faces for x in face[i::3]] for i in range(3)]
    return list(map(min, axes)), list(map(max, axes))


def verify(info, placed, sources):
    objects = re.split(r"(?m)^\[.*\]$", info)[1:]
    if len(objects) != len(sources):
        raise ValueError("Unexpected object count")
    error, offset, boxes = 0.0, 0, []
    for obj, (path, shift) in zip(objects, sources, strict=True):
        fields = dict(line.split(" = ", 1) for line in obj.splitlines() if " = " in line)
        original = triangles(path)
        if (fields["manifold"] != "yes" or int(fields["number_of_parts"]) != 1
                or int(fields["number_of_facets"]) != len(original)):
            raise ValueError("Unexpected topology")
        actual = placed[offset:offset + len(original)]
        offset += len(original)
        low, high = bounds(original)
        if shift is None:  # single STL, translated onto the bed by --center
            shift = [110 - (low[i] + high[i]) / 2 for i in range(2)] + [-low[2]]
        # Deliberately require unchanged object, facet and corner order.
        for before, after in zip(original, actual, strict=True):
            for i, x in enumerate(before):
                error = max(error, abs(x + shift[i % 3] - after[i]))
        if error > EPS:
            raise ValueError(f"Vertex moved or reordered ({error:g} mm)")
        a, b = bounds(actual)
        for i, axis in enumerate("xyz"):
            size = high[i] - low[i]
            for value in (float(fields["size_" + axis]), b[i] - a[i]):
                if not abs(value - size) <= EPS:
                    raise ValueError("Unexpected dimensions")
        if min(a) < -EPS or max(b) > 220 + EPS or abs(a[2]) > EPS:
            raise ValueError("Off bed")
        boxes.append((a, b))
    if offset != len(placed):
        raise ValueError("Unexpected extra triangles")
    gaps = [
        max(max(c[i] - b[i], a[i] - d[i]) for i in range(2))
        for (a, b), (c, d) in combinations(boxes, 2)
    ]
    if gaps and min(gaps) < 5 - EPS:
        raise ValueError("Insufficient separation")
    low, high = bounds(placed)
    result = dict(manifold_objects=len(objects), facets=offset, max_error_mm=round(error, 8))
    if gaps:
        result["gap_mm"] = round(min(gaps), 6)
    for i, axis in enumerate("xyz"):
        result["min_" + axis] = round(low[i], 6)
        result["size_" + axis] = round(high[i] - low[i], 6)
    return result


def estimate(path):
    # Read PrusaSlicer's own normal-mode estimate. Never execute the toolpath.
    with path.open(encoding="utf-8") as f:
        lines = [line.rstrip("\n")[2:] for line in f if line.startswith("; ") and " = " in line]
    fields = dict(line.split(" = ", 1) for line in lines)
    expected = dict(line.split(" = ", 1) for line in PROFILE.read_text().splitlines())
    if not expected.items() <= fields.items():
        raise ValueError("Print profile changed")
    length = float(fields["filament used [mm]"])
    time = fields["estimated printing time (normal mode)"]
    units = dict(d=86400, h=3600, m=60, s=1)
    if not re.fullmatch(r"(?:[0-9]+[dhms] )*[0-9]+[dhms]", time):
        raise ValueError("Unexpected time format")
    seconds = sum(int(v[:-1]) * units[v[-1]] for v in time.split())
    if not math.isfinite(length) or length <= 0 or seconds <= 0:
        raise ValueError("Invalid estimate")
    return dict(estimated_filament_mm=length, estimated_seconds=seconds)


def inspect_slice(slicer, model, sources):
    with TemporaryDirectory() as tmp:
        command = [slicer, "--datadir", tmp, "--threads", "1", "--load", PROFILE, "--dont-arrange"]
        if model.suffix == ".stl":
            command.extend(["--center", "110,110"])
        placed = Path(tmp) / "placed.stl"
        code = Path(tmp) / "estimate.gcode"
        info = subprocess.check_output(
            [*command, "--info", "--export-stl", "-o", placed, model], text=True
        )
        checks = verify(info, triangles(placed), sources)
        subprocess.run(
            [*command, "--export-gcode", "-o", code, model], check=True, stdout=sys.stderr
        )
        return dict(file=model.name, sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                    **checks, **estimate(code))


def audit(slicer, root, records):
    case = records[0]["case"]
    if records[0].get("plate") != "ok":
        row, = records
        yield dict(case=case, kind="stopped", full_check=row.get("export", row["plan"]))
        return
    folder = root / "plate"
    plate = json.loads((folder / "manifest.json").read_text())["plate"]
    sources = [(root / "trials" / obj["stl"], obj["translation_mm"]) for obj in plate["objects"]]
    yield dict(case=case, kind="plate", **inspect_slice(slicer, folder / plate["file"], sources))
    for kind in ("coupon", "full"):
        for row in records:
            n = int(row["trial"])
            if kind == "coupon":
                path = root / "trials" / f"{n:02d}.stl"
            elif row.get("crop_back") == "ok":
                path = root / f"full-{n}" / f"full-{n:02d}.stl"
            else:
                continue
            yield dict(case=case, kind=kind, diameter_mm=row["diameter_mm"],
                       full_check=row["apply"], **inspect_slice(slicer, path, [(path, None)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--slicer", default="prusa-slicer")
    parser.add_argument("--case", choices=[r["id"] for r in fetch.rows()])
    args = parser.parse_args()
    version = subprocess.check_output([args.slicer, "--help"], text=True).splitlines()[0]
    print(version, file=sys.stderr)
    if not version.startswith("PrusaSlicer-2.9.6+"):
        raise SystemExit("Expected PrusaSlicer 2.9.6")
    with (fetch.HERE / "roundtrip.csv").open() as f:
        reference = list(csv.DictReader(f))
    writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
    writer.writeheader()
    selections = fetch.rows()
    if [r["id"] for r in selections] != [f"E{n:02d}" for n in range(1, 21)]:
        raise ValueError("Expected the 20 selected cases in order")
    for row in selections:
        case = row["id"]
        if args.case and case != args.case:
            continue
        print(case, file=sys.stderr, flush=True)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            records = list(roundtrip.audit(row, args.cache, root))
            actual = [{k: str(r.get(k, "")) for k in roundtrip.FIELDS} for r in records]
            if actual != [r for r in reference if r["case"] == case]:
                raise ValueError(f"{case} differs from roundtrip.csv")
            for result in audit(args.slicer, root, records):
                writer.writerow(result)
                sys.stdout.flush()


if __name__ == "__main__":
    main()
