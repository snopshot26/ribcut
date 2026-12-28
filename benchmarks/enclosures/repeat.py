"""Compare three crop widths on the development sample or replay edits to E01."""

import argparse
import csv
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

if __package__:
    from . import fetch
else:
    import fetch

sys.path.insert(0, str(fetch.HERE.parents[1]))
import ribcut as rc  # noqa: E402


WIDTHS = (24, 18, 12)
EPS = 1e-6  # mm³
FIELDS = (
    "id family source_face width_mm status blank_face volume_mm3 "
    "retained_pct patch_mm3 common_mm3 missing_mm3"
).split()


def check_patch(shape, patch):
    overlap = shape.common(patch)
    rest = patch.cut(shape)
    if not overlap.isValid() or not rest.isValid():
        raise ValueError("Invalid support Boolean")
    a, b, c = patch.Volume, overlap.Volume, rest.Volume
    good = abs(a - b) <= EPS and abs(c) <= EPS and not rest.Solids
    return good, dict(patch_mm3=a, common_mm3=b, missing_mm3=c)


def blank_for(source, face, width):
    profile, manual = rc.trial_options(None, None, None, None, None, width, False)
    prepared, _, _ = rc.prepare_trials(source, face, width, profile, manual, False)
    return prepared[3]


def audit(blank, hole, patch):
    """Repeat the wall check on the result and test the entire support box."""
    blank = rc.valid(blank)
    face = rc.resolve_bore(blank, hole)["face"]
    wall = rc.selected_wall(blank, face)
    geometry = rc.bore(wall)
    rc.enough_wall(blank, *geometry, geometry[3] + 0.05 + rc.RADIAL_STOCK, wall)
    good, volumes = check_patch(blank, patch)
    return dict(
        status="ok" if good else "lost_patch",
        blank_face=face,
        volume_mm3=blank.Volume,
        **volumes,
    )


def widths(cache, row):
    source = fetch.load(cache, row)
    face = int(row["face"])
    hole = rc.bore_record(rc.selected_wall(source, face), face)
    patch = fetch.box(row)
    if not check_patch(source, patch)[0]:
        raise ValueError("Source support missing")
    for width in WIDTHS:
        record = dict(
            id=row["id"], family=row["family"], source_face=face, width_mm=width
        )
        stage = "prepare"
        try:
            blank = blank_for(source, face, width)
            stage = "audit"
            record.update(audit(blank, hole, patch))
            record["retained_pct"] = 100 * blank.Volume / source.Volume
        except rc.Refusal as exc:
            record["status"] = f"{stage}/{exc.code}"
        yield record


def lower_half(executable, folder, topology, axis, stop):
    """Present one world coordinate as Z, with its minimum on the bed."""
    import Mesh

    vertices, triangles = topology
    low = min(p[axis] for p in vertices)
    a, b = (axis + 1) % 3, (axis + 2) % 3
    rotated = [rc.App.Vector(p[a], p[b], p[axis] - low) for p in vertices]
    Mesh.Mesh((rotated, triangles)).write(str(folder / "input.stl"))
    height = stop - low
    subprocess.run(
        [
            executable,
            "--threads",
            "1",
            "--dont-arrange",
            "--no-ensure-on-bed",
            "--cut",
            str(height),
            "--export-3mf",
            "input.stl",
        ],
        cwd=folder,
        stdout=subprocess.PIPE,
        check=True,
    )
    with ZipFile(folder / "input.3mf") as archive:
        root = ET.fromstring(archive.read("3D/3dmodel.model"))
    items = root.findall("{*}build/{*}item")
    if len(items) != 2 or root.get("unit", "millimeter") != "millimeter":
        raise ValueError("Expected two cut objects in mm")
    kept = []
    for item in items:
        if item.get("transform", "") != "1 0 0 0 1 0 0 0 1 0 0 0":
            raise ValueError(f"Unexpected slicer placement {item.attrib}")
        obj = root.find(
            "{*}resources/{*}object[@id='%s']/{*}mesh" % item.get("objectid")
        )
        points = [
            tuple(float(p.get(k)) for k in "xyz")
            for p in obj.findall("{*}vertices/{*}vertex")
        ]
        if (
            abs(max(p[2] for p in points) - height) < 1e-4
            and abs(min(p[2] for p in points)) < 1e-4
        ):
            faces = [
                tuple(int(t.get(k)) for k in ("v1", "v2", "v3"))
                for t in obj.findall("{*}triangles/{*}triangle")
            ]
            restored = [
                (z + low, x, y) if axis == 0 else (y, z + low, x) for x, y, z in points
            ]
            kept.append((restored, faces))
    if len(kept) != 1:
        raise ValueError("Could not identify the retained half")
    return kept[0]


def slicer(executable, source, hole, patch):
    import Mesh

    topology = source.tessellate(0.005)
    for axis in (0, 1):
        with TemporaryDirectory() as folder:
            stop = hole["start_mm"][axis] + 12
            topology = lower_half(executable, Path(folder), topology, axis, stop)
    mesh = Mesh.Mesh(([rc.App.Vector(*v) for v in topology[0]], topology[1]))
    if not mesh.isSolid() or mesh.countComponents() != 1:
        raise ValueError("Expected one closed mesh")
    # Conservative proxy specific to the E01 wall. No triangle bounds may
    # touch the box. A ray from its center must exit the expected outer wall.
    box = patch.BoundBox
    low = (box.XMin, box.YMin, box.ZMin)
    high = (box.XMax, box.YMax, box.ZMax)
    for facet in mesh.Facets:
        if all(
            max(coords) >= lo and min(coords) <= hi
            for coords, lo, hi in zip(zip(*facet.Points), low, high)
        ):
            raise ValueError("Cannot confirm mesh support")
    hits = mesh.nearestFacetOnRay(box.Center, rc.App.Vector(-1, 0.1, 0.2))
    if len(hits) != 1:
        raise ValueError("Missing outer wall")
    index, hit = next(iter(hits.items()))
    if abs(hit[0] - (box.XMin - 0.5)) > 1e-4 or mesh.Facets[index].Normal[0] > -0.999:
        raise ValueError("Unexpected outer wall")
    x, y, z = hole["start_mm"]
    radius = hole["diameter_mm"] / 2
    for level in (z, z + hole["depth_mm"]):
        angles = sorted(
            math.atan2(v - y, u - x)
            for u, v, w in topology[0]
            if abs(w - level) < 1e-4 and abs(math.hypot(u - x, v - y) - radius) < 1e-4
        )
        if (
            not angles
            or max(
                b - a for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])
            )
            > 0.2
        ):
            raise ValueError("Missing mesh rim")
    return dict(status="mesh_proxy", volume_mm3=mesh.Volume, patch_mm3=patch.Volume)


def revisions(cache, row, executable):
    base = fetch.load(cache, row)
    vec = rc.App.Vector
    tool = rc.Part.makeCylinder(2.15, 4, vec(-42, -42, -1))
    edited = rc.valid(base.cut(tool))
    doc = rc.App.newDocument()
    try:
        body = doc.addObject("Part::Feature", "Body")
        window = doc.addObject("Part::Box", "Window")
        window.Length, window.Width, window.Height = 24, 24, 12
        window.Placement = rc.App.Placement(vec(-54, -54, -6), rc.App.Rotation())
        common = doc.addObject("Part::Common", "Linked")
        common.Base, common.Tool = body, window
        for revision, shape, dx, diameter in (
            ("A", base, 0, 4.2),
            ("B", edited, 0, 4.3),
            ("C", edited, -6, 4.3),
        ):
            source = shape.copy()
            patch = fetch.box(row)
            source.translate(vec(dx, 0, 0))
            patch.translate(vec(dx, 0, 0))
            hole = rc.resolve_bore(
                source,
                dict(
                    start_mm=[-42 + dx, -42, -1],
                    axis=[0, 0, 1],
                    depth_mm=4,
                    diameter_mm=diameter,
                ),
            )
            if not check_patch(source, patch)[0]:
                raise ValueError("Source patch missing")
            body.Shape = source
            doc.recompute()
            yield revision, hole, "linked", audit(common.Shape, hole, patch)
            if dx:
                window.Placement = rc.App.Placement(
                    vec(-54 + dx, -54, -6), rc.App.Rotation()
                )
                doc.recompute()
                yield revision, hole, "recentered", audit(common.Shape, hole, patch)
            blank = blank_for(source, hole["face"], 24)
            yield revision, hole, "ribcut", audit(blank, hole, patch)
            if executable:
                yield revision, hole, "slicer", slicer(executable, source, hole, patch)
    finally:
        rc.App.closeDocument(doc.Name)


def write_rows(fields, records):
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for record in records:
        writer.writerow(
            {k: f"{v:.6f}" if isinstance(v, float) else v for k, v in record.items()}
        )
        sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    cases = [r for r in fetch.rows() if r["split"] == "development"]
    if [r["id"] for r in cases] != [f"E{i:02}" for i in range(1, 17)]:
        raise ValueError("Development sample changed")
    parser.add_argument("--case", choices=[r["id"] for r in cases])
    parser.add_argument("--revisions", action="store_true", help="replay edits to E01")
    parser.add_argument("--slicer", help="absolute path to PrusaSlicer for --revisions")
    args = parser.parse_args()
    if args.slicer is not None and (not args.revisions or not args.slicer):
        parser.error("supply a PrusaSlicer executable with --revisions")
    if args.revisions:
        if args.case:
            parser.error("--revisions always uses E01")
        fields = (
            "revision method source_face diameter_mm status blank_face "
            "volume_mm3 patch_mm3 common_mm3 missing_mm3"
        ).split()
        records = (
            dict(
                revision=revision,
                method=method,
                source_face=hole["face"],
                diameter_mm=f"{hole['diameter_mm']:.1f}",
                **record,
            )
            for revision, hole, method, record in revisions(
                args.cache, cases[0], args.slicer
            )
        )
        write_rows(fields, records)
    else:
        selected = (r for r in cases if not args.case or r["id"] == args.case)
        write_rows(FIELDS, (item for r in selected for item in widths(args.cache, r)))


if __name__ == "__main__":
    main()
