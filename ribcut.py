"""Extract insert-fit coupons from a single solid. Geometry is in millimeters."""

import argparse
import hashlib
import json
from math import degrees, frexp, hypot, isclose, isfinite, pi, tan
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple


RADIAL_STOCK = 0.4


def settings(deltas, mode, width):
    if mode not in ("diameter", "radius"):
        raise ValueError("Use diameter or radius")
    values = [float(x) * (2 if mode == "radius" else 1) for x in deltas.split(",")]
    if not 1 <= len(values) <= 20 or any(not isfinite(v) for v in values):
        raise ValueError("Supply 1 to 20 finite adjustments")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate adjustment")
    if not isfinite(width) or width <= 0:
        raise ValueError("Width must be positive")
    return values


def cad():
    global App, Part
    import FreeCAD as App
    import Part


def valid(shape):
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("Expected one valid connected solid")
    solid = shape.Solids[0]
    if solid.Volume <= 0 or len(solid.Faces) != len(shape.Faces):
        raise ValueError("Unexpected shell or reversed solid")
    return solid


def load_step(path):
    cad()
    path = Path(path)
    if path.suffix.lower() not in (".step", ".stp") or not path.is_file():
        raise ValueError("Choose a STEP file")
    return valid(Part.read(str(path.resolve())))


def bore(face):
    surface = face.Surface
    if not isinstance(surface, Part.Cylinder):
        raise ValueError("Select a cylindrical face")
    u, U, v, V = face.ParameterRange
    radius = surface.Radius
    length = V - v
    if not (isclose(U - u, 2*pi, abs_tol=1e-6)
            and isclose(face.Area, 2*pi*radius*length, rel_tol=1e-7)):
        raise ValueError("Split or trimmed cylindrical wall")
    mid = ((u + U)/2, (v + V)/2)
    normal = face.normalAt(*mid)
    # Evaluate each endpoint on the actual placed surface, including reversed axes.
    at = lambda t: face.valueAt(mid[0], t)
    axis = at(V) - at(v)
    axis.normalize()
    across = face.valueAt(u, mid[1]) - face.valueAt(*mid)
    if normal.dot(across) <= 0:
        raise ValueError("External cylinder")
    start = at(v) + across * 0.5
    return start, axis, length, radius


def candidates(shape):
    for i, face in enumerate(shape.Faces, start=1):
        try:
            start, axis, length, radius = bore(face)
        except ValueError:
            continue
        yield dict(face=i, diameter_mm=radius*2, depth_mm=length,
                   start_mm=list(start), axis=list(axis))


class DrillPoint(NamedTuple):
    base: object
    direction: object
    half_angle: float

    def height(self, radius):
        return radius / tan(self.half_angle)

    def cutter(self, radius):
        return Part.makeCone(radius, 0, self.height(radius), self.base, self.direction)


def drill_point(shape, wall, pos, direction, radius, outer):
    # Only a complete cone sharing the circular rim can replace a planar end.
    for edge in wall.Edges:
        if not isinstance(edge.Curve, Part.Circle) or (edge.Curve.Center - pos).Length > 1e-6:
            continue
        for face in shape.ancestorsOfType(edge, Part.Face):
            cone = face.Surface
            if not isinstance(cone, Part.Cone):
                continue
            point = DrillPoint(pos, direction, abs(cone.SemiAngle))
            height = point.height(radius)
            apex = pos + direction * height
            if not (90 - 1e-6 <= degrees(2*point.half_angle) <= 150 + 1e-6
                    and (cone.Apex - apex).Length < 1e-6
                    and cone.Axis.cross(direction).Length < 1e-7
                    and len(face.Edges) == 3 and any(e.Degenerated for e in face.Edges)
                    and isclose(edge.Length, 2*pi*radius, rel_tol=1e-7)
                    and isclose(face.Area, pi*radius*hypot(radius, height), rel_tol=1e-7)):
                raise ValueError("Expected a complete coaxial drill point (90 to 150 degrees)")
            # Check the void separately so an obstruction cannot mask missing stock.
            cavity = point.cutter(radius)
            depth = point.height(outer - RADIAL_STOCK) + 0.1
            envelope = Part.makeCylinder(outer, depth, pos, direction)
            if (abs(shape.common(cavity).Volume) > 1e-7 or
                    not isclose(shape.common(envelope).Volume, envelope.Volume - cavity.Volume,
                                rel_tol=1e-7, abs_tol=1e-7)):
                raise ValueError("Interrupted or insufficient stock around drill point")
            return point
    return None


def enough_wall(shape, start, axis, length, radius, outer, wall=None):
    # A short end probe alone could mistake a wider counterbore for open air.
    for hole in candidates(shape):
        other_axis = App.Vector(*hole["axis"])
        if abs(other_axis.dot(axis)) < 1 - 1e-7:
            continue
        base = App.Vector(*hole["start_mm"])
        far = base + other_axis * hole["depth_mm"]
        if any((p - q).Length < 1e-6 for p in (base, far) for q in (start, start + axis*length)):
            if abs(hole["diameter_mm"] - radius*2) > 1e-6:
                raise ValueError("Stepped or counterbored hole")
    # A complete ring must already exist around the entire axial interval.
    ring_volume = pi * (outer**2 - radius**2) * length
    envelope = Part.makeCylinder(outer, length, start, axis)
    if not isclose(shape.common(envelope).Volume, ring_volume, rel_tol=1e-6):
        raise ValueError("Interrupted wall or less than 0.4 mm radial stock remaining")
    point = None
    openings = 0
    for pos, direction in ((start, -axis), (start + axis*length, axis)):
        tip = drill_point(shape, wall, pos, direction, radius, outer) if wall else None
        if tip:
            point = tip
            continue
        probe = Part.makeCylinder(outer, 0.1, pos, direction)
        volume = shape.common(probe).Volume
        if abs(volume) < 1e-7:
            openings += 1
        elif not isclose(volume, probe.Volume, rel_tol=1e-6):
            raise ValueError("End is stepped, chamfered, or too thin")
    if not openings:
        raise ValueError("Bore has no open end")
    return point


def crop(shape, start, axis, width):
    side = App.Vector(1, 0, 0) if abs(axis.x) < 0.9 else App.Vector(0, 1, 0)
    other = axis.cross(side)
    other.normalize()
    side = other.cross(axis)
    depth = shape.BoundBox.DiagonalLength + 1
    center = start - axis * depth
    corners = [center + (side*x + other*y)*(width/2)
               for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    prism = Part.Face(Part.makePolygon(corners + corners[:1])).extrude(axis*(2*depth))
    return valid(shape.common(prism))


def resize(shape, start, axis, length, radius, new, point=None):
    if new == radius:
        return shape.copy()
    if new < radius:
        # Overlap the existing material. A merely tangent plug is unreliable in OCC.
        if point:
            # Fill through the old apex, using only the verified stock envelope.
            plug = Part.makeCylinder(radius + 0.1, length + point.height(radius) + 0.05,
                                     point.base - point.direction*length, point.direction)
        else:
            plug = Part.makeCylinder(radius + 0.1, length, start, axis)
        shape2 = shape.fuse(plug)
    else:
        shape2 = shape
    cutter = Part.makeCylinder(new, length, start, axis)
    expected = pi * (radius**2 - new**2) * length
    if point:
        cutter = cutter.fuse(point.cutter(new))
        expected += pi/3 * (radius**2 * point.height(radius) - new**2 * point.height(new))
    result = valid(shape2.cut(cutter).removeSplitter())
    if not isclose(result.Volume - shape.Volume, expected, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError("Unexpected volume change after resizing")
    return result


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def export(shape, folder, name):
    import Mesh
    step = folder / (name + ".step")
    stl = folder / (name + ".stl")
    # Binary STL stores 32-bit coordinates. A solid mesh can still lose
    # its bore tolerance when translated far from the model origin.
    box = shape.BoundBox
    magnitude = max(map(abs, (box.XMin, box.XMax, box.YMin, box.YMax, box.ZMin, box.ZMax)))
    if 2.0 ** (frexp(magnitude)[1] - 24) > 0.005:
        raise ValueError("STL precision exceeds 0.005 mm. Move the model closer to the origin.")
    shape.exportStep(str(step))
    points, triangles = shape.tessellate(0.005)
    mesh = Mesh.Mesh([[points[i] for i in triangle] for triangle in triangles])
    if not mesh.isSolid():
        raise ValueError("Open mesh, refusing export")
    mesh.write(str(stl))
    return dict(step=step.name, stl=stl.name, volume_mm3=shape.Volume,
                step_sha256=digest(step), stl_sha256=digest(stl))


def generate(shape, face, output, width=24., deltas="-0.1,0,0.1", mode="diameter",
             apply=None, source_hash=None):
    cad()
    values = settings(deltas, mode, width)
    if apply is not None and not 1 <= apply <= len(values):
        raise ValueError("Choose an existing trial number for --apply")
    target = Path(output).absolute()
    if target.exists():
        raise ValueError("Output already exists. Choose a new folder")
    shape = valid(shape)
    if not 1 <= face <= len(shape.Faces):
        raise ValueError("Invalid face index")
    wall = shape.Faces[face-1]
    start, axis, length, radius = bore(wall)
    radii = [radius + delta/2 for delta in values]
    if any(0 < abs(delta) < 0.01 - 1e-9 for delta in values) or any(
        abs(a-b) < 0.01 - 1e-9 for i, a in enumerate(values) for b in values[:i]
    ):
        raise ValueError("Use diameter changes and trial spacing of at least 0.01 mm")
    outer = max(radius, *radii) + RADIAL_STOCK
    if min(radii) < 0.1 or width <= 2*outer:
        raise ValueError("Bore too small or crop too narrow")
    point = enough_wall(shape, start, axis, length, radius, outer, wall)
    blank = crop(shape, start, axis, width)
    data = dict(schema=1, freecad_version=".".join(App.Version()[:3]),
                source_sha256=source_hash, source_volume_mm3=shape.Volume,
                face=face, diameter_mm=radius*2, start_mm=list(start), axis=list(axis),
                depth_mm=length, width_mm=width, input_mode=mode,
                input_deltas_mm=[float(d) for d in deltas.split(",")], variants=[])
    if point:
        data["drill_point"] = dict(included_angle_deg=degrees(2*point.half_angle),
                                   depth_mm=point.height(radius), direction=list(point.direction))
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmpdir:
        tmp = Path(tmpdir)
        for i, (delta, new) in enumerate(zip(values, radii), 1):
            label = f"{i:02d}"
            coupon = resize(blank, start, axis, length, radius, new, point)
            data["variants"].append(dict(id=label, diameter_mm=new*2, delta_mm=delta,
                                         **export(coupon, tmp, label)))
            if point:
                data["variants"][-1]["point_depth_mm"] = point.height(new)
            if i == apply:
                full = resize(shape, start, axis, length, radius, new, point)
                data["full_part"] = dict(id=label, **export(full, tmp, "full-" + label))
        (tmp / "manifest.json").write_text(json.dumps(data, indent=2) + "\n")
        tmp.rename(target)
    return data


def sample(folder):
    cad()
    folder = Path(folder).absolute()
    folder.mkdir(parents=True, exist_ok=True)
    if any((folder / ("bracket." + ext)).exists() for ext in ("step", "stl")):
        raise ValueError("Sample already exists")
    v = App.Vector
    plate = Part.makeBox(64, 44, 3, v(-32, -22, 0))
    boss = Part.makeCylinder(4.5, 12, v(0, 0, 3))
    rib = Part.Face(Part.makePolygon([v(x, -1.3, z) for x, z in
                                     [(3, 3), (15, 3), (3, 14), (3, 3)]]))
    body = plate.fuse(boss).fuse(rib.extrude(v(0, 2.6, 0)))
    body = body.fuse(Part.makeBox(64, 3, 10, v(-32, 19, 3)))
    body = body.cut(Part.makeCylinder(2.1, 14, v(0, 0, 2)))
    for x in (-25, 25):
        for y in (-15, 12):
            body = body.cut(Part.makeCylinder(2.5, 5, v(x, y, -1)))
    return export(valid(body.removeSplitter()), folder, "bracket")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sample").add_argument("folder")
    sub.add_parser("inspect").add_argument("step")
    gen = sub.add_parser("generate")
    gen.add_argument("step")
    gen.add_argument("output")
    gen.add_argument("--face", type=int, required=True)
    gen.add_argument("--width", type=float, default=24.)
    gen.add_argument("--mode", choices=("radius", "diameter"), default="diameter")
    gen.add_argument("--deltas", default="-0.1,0,0.1")
    gen.add_argument("--apply", type=int)
    args = parser.parse_args()
    if args.command == "sample":
        result = sample(args.folder)
    elif args.command == "inspect":
        result = list(candidates(load_step(args.step)))
    else:
        result = generate(load_step(args.step), args.face, args.output, args.width,
                          args.deltas, args.mode, args.apply, digest(args.step))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"RibCut error: {exc}")
