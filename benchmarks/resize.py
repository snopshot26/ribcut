"""Check first-face export regression and replay the former volume failures."""

import argparse
import csv
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from corpus import FIELDS, HERE, inputs
from funnel import check_keys, read_table

sys.path.insert(0, str(HERE.parent))
import ribcut as rc  # noqa: E402
from test_plate import Plate  # noqa: E402


# The other four faces on 219 failed the stock check. Run mountings.py to
# verify all of them. Face 14 is the successful mirror control for face 15.
CASES = {
    "018": [21],
    "019": [21],
    "021": [21],
    "137": [2],
    "170": [2],
    "203": [2],
    "219": [7, 9, 11, 14, 15],
}


def compare(path):
    """Require the same first face and retain each earlier success, by name."""
    fields = " ".join(FIELDS)
    old = read_table(HERE / "adaptive.csv", fields)
    new = read_table(path, fields)
    check_keys(path.name, new.keys(), old.keys())
    if len(old) != 228 or sum(row["status"] == "ok" for row in old.values()) != 143:
        raise ValueError("Unexpected baseline")
    for name, row in old.items():
        current = new[name]
        if any(row[k] != current[k] for k in ("face", "candidates", "diameter_mm")):
            raise ValueError(f"{name}: candidate selection changed")
        if row["status"] == "ok" and current != row:
            raise ValueError(f"{name}: regression in earlier export or width choice")
        case = Path(name).stem
        if case in CASES:
            width, reason = (
                ("21.0", "disconnected") if case == "021" else ("24.0", "requested")
            )
            if (
                "volume change" not in row["reason"]
                or int(row["face"]) != CASES[case][0]
                or current["status"] != "ok"
                or current["width_mm"] != width
                or current["reason"] != reason
            ):
                raise ValueError(f"{name}: unexpected result for resize case")
        elif row["status"] != current["status"]:
            raise ValueError(f"{name}: unexpected outcome change")


def check_rims(mesh, geometry, radius):
    """Test STL vertices against both directed STEP rim circles."""
    start, axis, length, _ = geometry
    u, v = rc.crop_axes(axis)
    circles = [set(), set()]
    for vertex in mesh.Topology[0]:
        point = rc.App.Vector(*vertex) - start
        x, y = point.dot(u), point.dot(v)
        if abs(math.hypot(x, y) - radius) > 1e-5:
            continue
        for circle, expected in zip(circles, (0, length)):
            if abs(point.dot(axis) - expected) <= 1e-5:
                circle.add(math.atan2(x, y))
    for circle in circles:
        angles = sorted(circle)
        if (
            len(angles) < 16
            or max(b - a for a, b in zip(angles, angles[1:] + [angles[0] + math.tau]))
            > math.pi / 6
        ):
            raise ValueError("Incomplete STL rim at the original axis or depth")
    return min(map(len, circles))


def check_change(initial, saved, geometry, tip, new, outer):
    """Check the analytic delta and both solid differences outside the bore."""
    start, axis, length, radius = geometry
    expected = math.pi * (radius**2 - new**2) * length
    mask = rc.Part.makeCylinder(outer, length, start, axis)
    if tip:
        expected += (
            math.pi / 3 * (radius**2 * tip.height(radius) - new**2 * tip.height(new))
        )
        mask = mask.fuse(
            rc.Part.makeCylinder(outer, tip.height(outer), tip.base, tip.direction)
        )
    if not math.isclose(
        saved.Volume - initial.Volume, expected, rel_tol=1e-6, abs_tol=1e-6
    ):
        raise ValueError("Wrong volume change after reopening STEP")
    if not check_differences(initial, saved, mask):
        # OCCT can return an invalid cut even for an exact copy of a solid
        # with a periodic wall. Repeat both differences on complementary halves.
        u, v = rc.crop_axes(axis)
        size = max(s.BoundBox.DiagonalLength for s in (initial, saved)) + 1
        totals = [0.0, 0.0]
        for sign in (-1, 1):
            corners = [
                start + (u * x + v * y - axis) * size
                for x, y in ((0, -1), (sign, -1), (sign, 1), (0, 1))
            ]
            prism = rc.Part.Face(rc.Part.makePolygon(corners + corners[:1])).extrude(
                axis * (2 * size)
            )
            halves = [shape.common(prism) for shape in (initial, saved)]
            for index, half in enumerate(halves):
                if half.isNull() or not half.isValid() or not half.Solids or half.Volume <= 0:
                    raise ValueError("Cannot partition the solid difference")
                totals[index] += half.Volume
            if not check_differences(*halves, mask):
                raise ValueError("Cannot verify the solid difference")
        if not rc.matches(totals, [initial.Volume, saved.Volume]):
            raise ValueError("Partition changed volume")


def check_differences(initial, saved, mask):
    """Return False only if a Boolean difference is indeterminate."""
    complete = True
    for left, right in ((initial, saved), (saved, initial)):
        diff = left.cut(right)
        if diff.isNull() or not diff.isValid():
            complete = False
            continue
        if diff.Solids:
            outside = diff.cut(mask)
            if (
                outside.isNull()
                or not outside.isValid()
                or outside.Solids
                or not rc.matches(outside.Volume, 0)
            ):
                raise ValueError("Material changed outside the bore envelope")
    return complete


def reopen(folder, item, initial, prepared, radius, label):
    import Mesh

    geometry, radii, tip, _, kind, _ = prepared
    outer = max(*radii, geometry[3]) + rc.RADIAL_STOCK
    step, stl = folder / item["step"], folder / item["stl"]
    if rc.digest(step) != item["step_sha256"] or rc.digest(stl) != item["stl_sha256"]:
        raise ValueError(f"{label}: file hash mismatch")
    solid = rc.load_step(step)
    if not rc.matches(solid.Volume, item["volume_mm3"]):
        raise ValueError(f"{label}: reopened volume mismatch")
    rc.check_guarded_solid(solid, (*geometry[:3], radius), outer, kind, tip, [], label)
    check_change(initial, solid, geometry, tip, radius, outer)
    mesh = Mesh.Mesh(str(stl))
    if not mesh.isSolid():
        raise ValueError(f"{label}: open STL")
    return solid, check_rims(mesh, geometry, radius)


def replay(path, face, root):
    source = rc.load_step(path)
    fingerprint = source.exportBrepToString()
    preview = rc.plan(path, face, auto_width=True)
    width = 21 if path.stem == "021" else 24
    prepared = rc.prepare(rc.load_step(path), face, 24, [-0.1, 0, 0.1], auto_width=True)
    geometry, radii, _, blank, _, choice = prepared
    out = root / "trials"
    result = rc.generate(
        source, face, out, source_hash=rc.digest(path), auto_width=True
    )
    rc.check_labels(result)
    if source.exportBrepToString() != fingerprint:
        raise ValueError("Source changed during trial generation")
    if (
        result["face"] != face
        or preview["face"] != face
        or result["auto_width"] != choice
        or preview["auto_width"] != choice
        or result["width_mm"] != width
        or preview["width_mm"] != width
        or not rc.matches(blank.Volume, preview["blank_volume_mm3"])
    ):
        raise ValueError("Plan and export disagree")
    rows = []
    for index, (item, radius, target) in enumerate(
        zip(result["variants"], radii, preview["trial_diameters_mm"], strict=True), 1
    ):
        if not rc.matches(item["diameter_mm"], target) or not rc.matches(
            2 * radius, target
        ):
            raise ValueError("Trial diameter changed")
        coupon, coupon_points = reopen(out, item, blank, prepared, radius, "coupon")
        folder = root / f"full-{index}"
        record = rc.apply(path, out, folder, index)
        if record["source_sha256"] != rc.digest(path):
            raise ValueError("Applied to a different source")
        full, full_points = reopen(
            folder, record["full_part"], source, prepared, radius, "full part"
        )
        if not rc.same_solid(rc.crop(full, *geometry[:2], width), coupon):
            raise ValueError("Reopened full part does not reproduce the coupon")
        rows.append(
            [
                path.name,
                face,
                width,
                round(preview["retained_percent"], 4),
                index,
                round(target, 6),
                round(geometry[2], 6),
                coupon_points,
                full_points,
            ]
        )
    if len(rows) != 3:
        raise ValueError("Expected three trials")
    packaged = root / "plate"
    report = rc.plate(out, packaged)
    if report["trials_manifest_sha256"] != rc.digest(out / "manifest.json"):
        raise ValueError("Packaged a different series")
    Plate().check_package(out, packaged)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("results", type=Path, help="Fresh corpus.py --auto-width CSV")
    parser.add_argument("--case", choices=CASES, help="Limit the additional CAD replay")
    args = parser.parse_args()
    compare(args.results)
    paths = {p.stem: p for p in inputs(args.cache, False)}
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "file face width_mm retained_percent trial diameter_mm depth_mm coupon_rim_min full_rim_min".split()
    )
    for case, faces in CASES.items():
        if args.case and case != args.case:
            continue
        for face in faces:
            print(f"{case}.step Face{face}", file=sys.stderr)
            with TemporaryDirectory() as folder:
                writer.writerows(replay(paths[case], face, Path(folder)))
                sys.stdout.flush()


if __name__ == "__main__":
    main()
