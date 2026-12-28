"""Extract insert-fit coupons from a single solid. Geometry is in millimeters."""

import argparse
from contextlib import contextmanager
from decimal import Decimal
from functools import partial
import hashlib
import json
from math import degrees, frexp, hypot, isclose, isfinite, pi, prod, tan
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


RESIZE_METHOD = "isolated-cut-v1"
RADIAL_STOCK = 0.4
WIDTH_FACTORS = (.875, .75, .625, .5, .375, .25, .125, 0., 1.25, 1.5, 2.)
DEFAULT_BED = (220., 220.)
DEFAULT_GAP = 5.
SOURCE_STEP = "source.step"
INSERT_GUIDE = ("https://cnckitchen.com/s/"
                "CNCKitchen_Heat-Set-Insert-Dimensions-and-Design-Guidelines.pdf#page=2")
DEFAULT_INSERT_STEP = 0.1


class Refusal(ValueError):
    """A failed RibCut geometry check, distinct from an exception raised by CAD."""

    def __init__(self, code, message, action, *, attempted_mm=()):
        super().__init__(code, message, action)
        self.code = code
        self.message = message
        self.action = action
        self.face = None
        self.attempted_mm = tuple(attempted_mm)

    def __str__(self):
        face = f" Face{self.face}" if self.face is not None else ""
        widths = ", ".join(f"{w:g}" for w in self.attempted_mm) or "none"
        return (f"[{self.code}]{face} {self.message}. "
                f"Widths tried (mm): {widths}. {self.action}.")


@contextmanager
def refusal_context(face, attempted_mm=()):
    """Report the original selection even if the STEP reader reordered faces."""
    try:
        yield
    except Refusal as error:
        error.face = face
        if attempted_mm:
            error.attempted_mm = tuple(attempted_mm)
        raise


def error_text(error):
    if isinstance(error, Refusal):
        return str(error)
    return f"{type(error).__name__}: {error}"


def cnc_insert(thread, length, outer, pilot, wall):
    """CNC Kitchen metric table, in order L, D1, D2, W."""
    return dict(manufacturer="CNC Kitchen", thread=thread, length_mm=length,
                outer_diameter_mm=outer, pilot_mm=pilot, min_wall_mm=wall,
                min_blind_depth_mm=length+1, min_through_depth_mm=length,
                wall_checked=False, source=INSERT_GUIDE)


INSERTS = {
    "cnc-m2x3": cnc_insert("M2", 3., 3.6, 3.2, 1.3),
    "cnc-m3x5.7": cnc_insert("M3", 5.7, 4.6, 4., 1.6),
    "cnc-m4x8.1": cnc_insert("M4", 8.1, 6.3, 5.7, 2.1),
}


def insert_plan(insert, step, compensation):
    if not isinstance(insert, str) or insert not in INSERTS:
        raise ValueError("Unknown insert profile. Run 'ribcut.py inserts' for exact IDs")
    if not number(step) or step < 0.01 or not number(compensation):
        raise ValueError("Use a finite insert step of at least 0.01 mm and finite compensation")
    profile = INSERTS[insert]
    center = round(profile["pilot_mm"] + compensation, 12)
    targets = [round(center-step, 12), center, round(center+step, 12)]
    if targets[0] < 0.2 or not isfinite(targets[2]) or len(set(targets)) != 3:
        raise ValueError("Insert trials need three distinct finite diameters of at least 0.2 mm")
    return dict(profile, id=insert, step_mm=step, compensation_mm=compensation,
                trial_diameters_mm=targets)


def check_insert_depth(plan, kind, depth):
    if kind not in ("blind", "through") or not number(depth):
        raise ValueError("Missing insert hole type or straight depth")
    minimum = plan[f"min_{kind}_depth_mm"]
    if depth < minimum - 1e-7:
        raise Refusal("insert_depth", f"{plan['id']} requires {minimum:g} mm straight depth "
                      f"for a {kind} hole, got {depth:g} mm",
                      "Measure the straight section without the drill point")


def checked_insert(plan):
    # Use a common outside radius even when compensation takes a trial past D1.
    diameter = max(plan["outer_diameter_mm"], *plan["trial_diameters_mm"])
    return dict(plan, wall_checked=True,
                wall_outer_radius_mm=round(diameter/2 + plan["min_wall_mm"], 13))


def check_insert_wall(shape, geometry, new, plan, part):
    """The resized solid must contain the entire straight annulus, including its ends."""
    start, axis, length, _ = geometry
    outer = plan["wall_outer_radius_mm"]
    envelope = Part.makeCylinder(outer, length, start, axis)
    ring = valid(envelope.cut(Part.makeCylinder(new, length, start, axis)))
    # Test for any missing solid, not a percentage of the total volume. A short
    # notch on a long bore can be much smaller than a relative volume tolerance.
    missing = ring.cut(shape)
    if missing.isNull() or not missing.isValid() or missing.Solids:
        action = ("Check nearby cuts in the original solid" if part == "full part"
                  else f"Check nearby cuts and a crop width of at least {2*outer:g} mm")
        raise Refusal("insert_wall", f"{plan['id']} requires {plan['min_wall_mm']:g} mm uninterrupted "
                      f"radial wall in the {part} over the full straight depth "
                      f"(out to radius {outer:g} mm)", action)


def settings(deltas, mode, width):
    if mode not in ("diameter", "radius"):
        raise ValueError("Use diameter or radius")
    values = [float(x) * (2 if mode == "radius" else 1) for x in deltas.split(",")]
    if not 1 <= len(values) <= 20 or any(not isfinite(v) for v in values):
        raise ValueError("Supply 1 to 20 finite adjustments")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate adjustment")
    if not number(width) or width <= 0:
        raise ValueError("Width must be positive")
    return values


def cad():
    global App, Part
    import FreeCAD as App
    import Part


def valid(shape):
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise Refusal("invalid_solid", "Expected one valid connected solid",
                      "Check the solid count and run Check geometry in FreeCAD")
    solid = shape.Solids[0]
    if solid.Volume <= 0 or len(solid.Faces) != len(shape.Faces):
        raise Refusal("invalid_shell", "Unexpected shell or reversed solid",
                      "Check the shell orientation and remove stray faces in CAD")
    return solid


def load_step(path):
    cad()
    path = Path(path)
    if path.suffix.lower() not in (".step", ".stp") or not path.is_file():
        raise ValueError("Choose a STEP file")
    return valid(Part.read(str(path.resolve())))


def read_step_snapshot(path):
    """Import the same bytes we hash, even if a CAD editor replaces the source."""
    path = Path(path)
    if path.suffix.lower() not in (".step", ".stp") or not path.is_file():
        raise ValueError("Choose a STEP file")
    return path.read_bytes()


def import_step_snapshot(raw):
    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "input.step"
        snapshot.write_bytes(raw)
        return load_step(snapshot)


def bore(face):
    surface = face.Surface
    if not isinstance(surface, Part.Cylinder):
        raise Refusal("not_cylindrical", "Select a cylindrical face",
                      "Inspect the inner wall of the intended bore")
    u, U, v, V = face.ParameterRange
    radius = surface.Radius
    length = V - v
    if not (isclose(U - u, 2*pi, abs_tol=1e-6)
            and isclose(face.Area, 2*pi*radius*length, rel_tol=1e-7)):
        raise Refusal("trimmed_wall", "Split or trimmed cylindrical wall",
                      "Check for a continuous 360-degree wall in the source")
    mid = ((u + U)/2, (v + V)/2)
    normal = face.normalAt(*mid)
    # Evaluate each endpoint on the actual placed surface, including reversed axes.
    base = face.valueAt(mid[0], v)
    axis = face.valueAt(mid[0], V) - base
    axis.normalize()
    across = face.valueAt(u, mid[1]) - face.valueAt(*mid)
    if normal.dot(across) <= 0:
        raise Refusal("external_cylinder", "External cylinder",
                      "Check that the selected wall faces into the bore")
    start = base + across * 0.5
    return start, axis, length, radius


def bore_record(face, index):
    start, axis, length, radius = bore(face)
    return dict(face=index, diameter_mm=radius*2, depth_mm=length,
                start_mm=list(start), axis=list(axis))


def candidates(shape):
    for i, face in enumerate(shape.Faces, start=1):
        try:
            hole = bore_record(face, i)
        except Refusal:
            continue
        yield hole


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
                raise Refusal("unsupported_end", "Expected a complete coaxial drill point (90 to 150 degrees)",
                              "Check for a chamfer or a truncated cone at the rim")
            # Check the void separately so an obstruction cannot mask missing stock.
            cavity = point.cutter(radius)
            depth = point.height(outer - RADIAL_STOCK) + 0.1
            envelope = Part.makeCylinder(outer, depth, pos, direction)
            if (abs(shape.common(cavity).Volume) > 1e-7 or
                    not isclose(shape.common(envelope).Volume, envelope.Volume - cavity.Volume,
                                rel_tol=1e-7, abs_tol=1e-7)):
                raise Refusal("drill_stock", "Interrupted or insufficient stock around drill point",
                              "Section the bore and check for cavities and clearance past the deepest tip")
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
                raise Refusal("step", "Stepped or counterbored hole",
                              "Section the bore and check for a second diameter at either rim")
    # A complete ring must already exist around the entire axial interval.
    ring_volume = pi * (outer**2 - radius**2) * length
    envelope = Part.makeCylinder(outer, length, start, axis)
    if not isclose(shape.common(envelope).Volume, ring_volume, rel_tol=1e-6):
        raise Refusal("insufficient_wall", "Interrupted wall or less than 0.4 mm radial stock remaining",
                      f"Check for uninterrupted material out to radius {outer:g} mm along the full bore")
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
            raise Refusal("unsupported_end", "End is stepped, chamfered, or too thin",
                          "Inspect both rims and the first 0.1 mm beyond each end")
    if not openings:
        raise Refusal("closed_bore", "Bore has no open end",
                      "Check that at least one rim opens to the outside")
    return point, "through" if openings == 2 else "blind"


class DisconnectedCrop(Refusal):
    """Only a valid multi-solid intersection is eligible for a width retry."""


def crop_axes(axis):
    side = App.Vector(1, 0, 0) if abs(axis.x) < 0.9 else App.Vector(0, 1, 0)
    other = axis.cross(side)
    other.normalize()
    return other.cross(axis), other


def crop(shape, start, axis, width):
    side, other = crop_axes(axis)
    bounds = shape.BoundBox
    depth = bounds.DiagonalLength + 1
    # The projected extent of the whole bounding box is conservative even
    # for an oblique bore. Leave touching cases to the normal intersection.
    offset = bounds.Center - start
    def extent(d):
        return abs(offset.dot(d)) + (abs(d.x)*bounds.XLength + abs(d.y)*bounds.YLength
                                     + abs(d.z)*bounds.ZLength)/2

    if (extent(side) < width/2 - 1e-6 and extent(other) < width/2 - 1e-6
            and extent(axis) < depth - 1e-6):
        return valid(shape)
    center = start - axis * depth
    corners = [center + (side*x + other*y)*(width/2)
               for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    prism = Part.Face(Part.makePolygon(corners + corners[:1])).extrude(axis*(2*depth))
    result = shape.common(prism)
    if not result.isNull() and len(result.Solids) > 1 and result.isValid():
        raise DisconnectedCrop("disconnected_crop", "Expected one valid connected solid",
                               "Try a different width or --auto-width", attempted_mm=[width])
    blank = valid(result)
    # At a tangency the prism can split a cylindrical face and give an
    # impossible volume gain. Keep the original only if nothing lies outside
    # the prism and merging the split faces reproduces the whole solid.
    if blank.Volume - shape.Volume > 1e-6:
        outside = shape.cut(prism)
        if (outside.isNull() or not outside.isValid() or outside.Solids
                or not matches(outside.Volume, 0)
                or not same_solid(valid(blank.copy().removeSplitter()), shape)):
            raise Refusal("volume_mismatch", "Crop volume exceeds the source",
                          "Check for tangency at the cut boundary and try a different width")
        return valid(shape)
    return blank


def width_candidates(width, outer, insert):
    """Keep the preferred width when safe, then try smaller cuts before wider ones."""
    wall = 2*checked_insert(insert)["wall_outer_radius_mm"] if insert else 0.
    # The stock test is strict. Give new cuts 0.01 mm extra on each side.
    minimum = max(2*outer, wall) + .02
    first = width if width > 2*outer and width >= wall else minimum
    attempted = []
    for candidate in [first] + [max(minimum, round(first*f, 12)) for f in WIDTH_FACTORS]:
        if candidate in attempted or not isfinite(candidate):
            continue
        attempted.append(candidate)
    return attempted


def adaptive_crop(shape, start, axis, width, outer, insert):
    attempted = []
    for candidate in width_candidates(width, outer, insert):
        attempted.append(candidate)
        try:
            blank = crop(shape, start, axis, candidate)
        except DisconnectedCrop:
            continue
        except Refusal as error:
            error.attempted_mm = tuple(attempted)
            raise
        reason = "requested" if candidate == width else "expanded"
        if len(attempted) > 1:
            reason = "disconnected"
        return blank, dict(requested_mm=width, attempted_mm=attempted, reason=reason)
    raise Refusal("disconnected_crop", "No connected crop at attempted widths",
                  "Check where the fragments join and try a different --width", attempted_mm=attempted)


def resize_cut(shape, start, axis, length, radius, new, point):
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
    return shape2.cut(cutter), expected


def resize(shape, start, axis, length, radius, new, point=None, *, reuse=False):
    if new == radius:
        return shape.copy()
    cut, expected = resize_cut(shape, start, axis, length, radius, new, point)
    # The cut can share faces with the blank and the original part.
    # removeSplitter may modify those faces in place, even on a valid result.
    result = valid(cut.copy(True, reuse).removeSplitter())
    if not isclose(result.Volume - shape.Volume, expected, rel_tol=1e-6, abs_tol=1e-6):
        raise Refusal("volume_mismatch", "Unexpected volume change after resizing",
                      "Check nearby features and verify the volume with a wider crop")
    return result


def resize_trial(shape, blank, geometry, new, point, insert, export_full):
    coupon = resize(blank, *geometry, new, point)
    full = resize(shape, *geometry, new, point) if insert or export_full else None
    if insert:
        check_insert_wall(full, geometry, new, insert, "full part")
        check_insert_wall(coupon, geometry, new, insert, "coupon")
    return coupon, full


def support_options(keep_box, search_retained, auto_width=False, max_retained=None):
    if search_retained is not None:
        if not number(search_retained) or not 0 < search_retained <= 100:
            raise ValueError("Use a --search-retained percentage above 0 and at most 100")
        if max_retained is not None:
            raise ValueError("Use either --search-retained or --max-retained")
        if keep_box is None:
            raise ValueError("--search-retained requires at least one --keep-box")
    if keep_box is None:
        return None
    if auto_width:
        raise ValueError("Use --keep-box with a fixed width or --search-retained instead of --auto-width")
    if not isinstance(keep_box, (list, tuple)) or not keep_box:
        raise ValueError("Supply at least one --keep-box")
    boxes = []
    for box in keep_box:
        if not isinstance(box, (list, tuple)) or len(box) != 6 or not all(map(number, box)):
            raise ValueError("Use six finite --keep-box coordinates in mm")
        spans = [b-a for a, b in zip(box[:3], box[3:])]
        if min(spans) <= 1e-7 or not isfinite(prod(spans)) or prod(spans) <= 1e-6:
            raise ValueError("Use increasing --keep-box bounds enclosing more than 0.000001 mm³")
        boxes.append(list(box))
    return boxes


def support_solid(box):
    spans = [b-a for a, b in zip(box[:3], box[3:])]
    return valid(Part.makeBox(*spans, App.Vector(*box[:3])))


def check_support(shape, boxes, part):
    """Check the entire required volume. Even a thin missing sliver is a failure."""
    for i, box in enumerate(boxes, 1):
        patch = support_solid(box)
        common = shape.common(patch)
        missing = patch.cut(shape)
        if (common.isNull() or missing.isNull() or not common.isValid() or not missing.isValid()
                or len(common.Solids) != 1 or missing.Solids or not matches(missing.Volume, 0)
                or not matches(common.Volume, patch.Volume)):
            raise Refusal("support_loss", f"Required box {i} is not intact in the {part}",
                          "Check the box in model coordinates, crop width and largest trial bore")


def check_guarded_solid(shape, geometry, outer, kind, point, boxes, part):
    """Re-identify the selected wall on the result and repeat the stock tests."""
    start, axis, depth, radius = geometry
    expected = dict(start_mm=list(start), axis=list(axis), depth_mm=depth, diameter_mm=2*radius)
    holes = matching_bores(shape, expected)
    if len(holes) != 1:
        raise Refusal("bore_changed", f"Cannot confirm the selected bore in the {part}",
                      "Compare the directed axis, straight depth and diameter with the source")
    wall = selected_wall(shape, holes[0]["face"])
    tip, actual = enough_wall(shape, *bore(wall), outer, wall)
    if (actual != kind or bool(point) != bool(tip) or
            (tip and (not matches(point.half_angle, tip.half_angle)
                      or not matches(list(point.direction), list(tip.direction))))):
        raise Refusal("bore_changed", f"Bore ends changed in the {part}",
                      "Check the opening and blind end in a section view")
    check_support(shape, boxes, part)


def protected_trial(shape, blank, geometry, new, point, insert, export_full, outer, kind, boxes):
    # Keep the source and blank pristine across candidate widths and trial sizes.
    coupon, full = resize_trial(shape.copy(), blank.copy(), geometry, new, point, insert, export_full)
    resized = (*geometry[:3], new)
    check_guarded_solid(coupon, resized, outer, kind, point, boxes, "resized coupon")
    if full is not None:
        check_guarded_solid(full, resized, outer, kind, point, boxes, "resized full part")
    return coupon, full


def search_widths(width, outer, insert):
    # Compare decimal mm so floating-point subtraction cannot flip a tie.
    target = Decimal(str(width))
    return sorted({width, *width_candidates(width, outer, insert)},
                  key=lambda w: (abs(Decimal(str(w)) - target), w))


def check_retained(retained, limit):
    if retained > limit and not isclose(retained, limit, rel_tol=1e-12):
        raise Refusal("retained_limit", f"Crop retains {retained:.6g}% of the original solid, "
                      f"above the {limit:g}% limit", "Check a narrower width with plan")


def protected_crop(shape, geometry, radii, point, kind, outer, insert, width, boxes, limit):
    check_support(shape, boxes, "source")
    if limit is None:
        with refusal_context(None, [width]):
            blank = crop(shape.copy(), *geometry[:2], width)
            check_guarded_solid(blank, geometry, outer, kind, point, boxes, "blank")
            return blank, None

    attempted, rejected = [], []
    profile = checked_insert(insert) if insert else None
    for candidate in search_widths(width, outer, insert):
        attempted.append(candidate)
        try:
            if candidate <= 2*outer:
                raise Refusal("narrow_crop", "Crop too narrow", f"Use a width above {2*outer:g} mm")
            blank = crop(shape.copy(), *geometry[:2], candidate)
            retained = 100*blank.Volume / shape.Volume
            check_retained(retained, limit)
            check_guarded_solid(blank, geometry, outer, kind, point, boxes, "blank")
            for new in radii:
                protected_trial(shape, blank, geometry, new, point, profile, False, outer, kind, boxes)
        except Refusal as error:
            rejected.append(dict(width_mm=candidate, code=error.code, message=error.message, action=error.action))
            continue
        return blank, dict(requested_mm=width, attempted_mm=attempted, rejected=rejected,
                           limit_percent=limit, retained_percent=retained)
    reasons = ", ".join(f"{r['width_mm']:g} mm [{r['code']}]" for r in rejected)
    error = Refusal("no_acceptable_width", f"No acceptable width at {limit:g}% or below. {reasons}",
                    "Check the support location and compare a fixed width with plan", attempted_mm=attempted)
    error.rejected = rejected
    raise error


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@contextmanager
def new_run(output, data):
    target = Path(output).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Output already exists. Choose a new folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmpdir:
        tmp = Path(tmpdir)
        yield tmp
        (tmp / "manifest.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        if target.exists() or target.is_symlink():
            raise ValueError("Output already exists. Choose a new folder")
        tmp.rename(target)


def trial_mesh(folder, trial, number):
    """Index identical binary STL vertices without rounding or changing winding."""
    label = f"{number:02d}"
    if (not isinstance(trial, dict) or trial.get("id") != label
            or trial.get("stl") != label + ".stl"):
        raise ValueError(f"Expected trial {label} and {label}.stl in order")
    diameter = trial.get("diameter_mm")
    if type(diameter) not in (int, float) or not isfinite(diameter) or diameter <= 0:
        raise ValueError(f"Invalid diameter for trial {label}")
    raw = (folder / trial["stl"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != trial.get("stl_sha256"):
        raise ValueError(f"STL hash mismatch for trial {label}")
    if len(raw) <= 84 or len(raw) != 84 + 50 * struct.unpack_from("<I", raw, 80)[0]:
        raise ValueError(f"Invalid binary STL for trial {label}")
    indices, faces, fans = {}, [], {}
    volume6 = 0.
    for xyz in struct.iter_unpack("<12x9f2x", memoryview(raw)[84:]):
        if not all(map(isfinite, xyz)):
            raise ValueError(f"Non-finite coordinates in trial {label}")
        a, b, c = xyz[:3], xyz[3:6], xyz[6:]
        face = tuple(indices.setdefault(v, len(indices)) for v in (a, b, c))
        faces.append(face)
        i, j, k = face
        # The oriented link at a vertex must form exactly one closed ring.
        for center, left, right in ((i, j, k), (j, k, i), (k, i, j)):
            ring = fans.setdefault(center, {})
            if left in ring:
                raise ValueError(f"Non-manifold edge or inconsistent winding in trial {label}")
            ring[left] = right
        # Use a mesh vertex as volume reference to avoid cancellation far from the origin.
        if len(faces) == 1:
            origin = a
        u, v, w = (tuple(x-y for x, y in zip(p, a)) for p in (b, c, origin))
        normal = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
        if not any(normal):
            raise ValueError(f"Degenerate triangle in trial {label}")
        volume6 -= sum(x*y for x, y in zip(normal, w))
    for ring in fans.values():
        start = current = next(iter(ring))
        for n in range(len(ring)):
            if current not in ring:
                raise ValueError(f"Open mesh in trial {label}")
            current = ring[current]
            if current == start and n + 1 < len(ring):
                raise ValueError(f"Disconnected vertex fan in trial {label}")
        if current != start or len(ring) < 3:
            raise ValueError(f"Open mesh or duplicate faces in trial {label}")

    # Separate shells require containment checks to distinguish cavities
    # from unrelated geometry. Keep plate generation conservative.
    seen, todo = {0}, [0]
    while todo:
        for neighbor in fans[todo.pop()]:
            if neighbor not in seen:
                seen.add(neighbor)
                todo.append(neighbor)
    if len(seen) != len(indices):
        raise ValueError(f"3MF requires one connected surface in trial {label}")
    if volume6 <= 0:
        raise ValueError(f"Expected positive oriented volume in trial {label}")
    return list(indices), faces


def plate_layout(meshes, bed, gap):
    """Center a grid of maximum mesh footprints, filling X before moving along Y."""
    if len(bed) != 2 or not all(isfinite(x) and x > 0 for x in (*bed, gap)):
        raise ValueError("Supply two positive finite bed dimensions and a positive finite gap")
    resolution = 2.0 ** (frexp(max(bed))[1] - 24)
    if resolution > 0.005:
        raise ValueError("Bed dimensions exceed 0.005 mm placement precision")
    if gap < 0.01:
        raise ValueError("Use a trial gap of at least 0.01 mm")
    bounds = []
    for vertices, _ in meshes:
        axes = list(zip(*vertices))
        low = list(map(min, axes))
        size = [max(axis)-lo for axis, lo in zip(axes, low)]
        bounds.append((low, size))
    width, depth, _ = map(max, zip(*(size for _, size in bounds)))
    count = len(meshes)
    if width > bed[0]:
        raise ValueError(f"Trial width {width:g} mm exceeds the bed width {bed[0]:g} mm")
    columns = max(n for n in range(1, count+1) if n*width + (n-1)*gap <= bed[0])
    rows = (count + columns-1) // columns
    span = [columns*width + (columns-1)*gap, rows*depth + (rows-1)*gap]
    if span[1] > bed[1]:
        raise ValueError(f"Trial grid needs {span[1]:g} mm of bed depth, got {bed[1]:g} mm")
    x0, y0 = ((limit-used)/2 for limit, used in zip(bed, span))
    positions = []
    for index, (low, size) in enumerate(bounds):
        row, col = divmod(index, columns)
        minimum = [x0 + col*(width+gap), y0 + row*(depth+gap), 0.]
        shift = [x-lo for x, lo in zip(minimum, low)]
        positions.append(dict(row=row+1, column=col+1, translation_mm=shift,
                              minimum_mm=minimum, size_mm=size))
    return span, positions


def write_plate(source, output, trials, bed, gap):
    if not isinstance(trials, list) or not 1 <= len(trials) <= 20:
        raise ValueError("Expected 1 to 20 trials")
    meshes = [trial_mesh(source, trial, n) for n, trial in enumerate(trials, 1)]
    span, positions = plate_layout(meshes, bed, gap)
    model = ET.Element("model", {"unit": "millimeter", "xml:lang": "en-US",
                                 "xmlns": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"})
    resources = ET.SubElement(model, "resources")
    build = ET.SubElement(model, "build")
    for number, (trial, mesh, item) in enumerate(zip(trials, meshes, positions), 1):
        name = f"Trial {trial['id']} · Ø{trial['diameter_mm']:.10g} mm"
        item.update(object_id=number, name=name, id=trial["id"], diameter_mm=trial["diameter_mm"],
                    stl=trial["stl"], stl_sha256=trial["stl_sha256"])
        obj = ET.SubElement(resources, "object", id=str(number), type="model", name=name)
        geometry = ET.SubElement(obj, "mesh")
        vertices = ET.SubElement(geometry, "vertices")
        triangles = ET.SubElement(geometry, "triangles")
        for x, y, z in mesh[0]:
            ET.SubElement(vertices, "vertex", x=str(x), y=str(y), z=str(z))
        for i, j, k in mesh[1]:
            ET.SubElement(triangles, "triangle", v1=str(i), v2=str(j), v3=str(k))
        transform = "1 0 0 0 1 0 0 0 1 " + " ".join(map(str, item["translation_mm"]))
        ET.SubElement(build, "item", objectid=str(number), transform=transform)

    types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    ET.SubElement(types, "Default", Extension="rels",
                  ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types, "Default", Extension="model",
                  ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml")
    rels = ET.Element("Relationships", xmlns="http://schemas.openxmlformats.org/package/2006/relationships")
    ET.SubElement(rels, "Relationship", Target="/3D/3dmodel.model", Id="rel-1",
                  Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel")
    path = output / "plate.3mf"
    with ZipFile(path, "x") as package:
        for key, root in (("[Content_Types].xml", types), ("_rels/.rels", rels),
                          ("3D/3dmodel.model", model)):
            # A fixed ZIP timestamp makes repeat runs comparable.
            xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            package.writestr(ZipInfo(key), xml, compress_type=ZIP_DEFLATED)
    return dict(file=path.name, sha256=digest(path), bed_mm=list(bed), gap_mm=gap,
                footprint_mm=span, objects=positions)


def number(value):
    return type(value) in (int, float) and isfinite(value)


def check_labels(manifest):
    """Check each printed label against the recorded adjustment, in input order."""
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int or manifest["schema"] != 1:
        raise ValueError("Expected a RibCut trial manifest")
    if "max_retained_percent" in manifest:
        limit = manifest["max_retained_percent"]
        if not number(limit) or not 0 < limit <= 100 or "width_search" in manifest:
            raise ValueError("Invalid maximum retained volume percentage")
    if "auto_width" in manifest:
        choice = manifest["auto_width"]
        if not isinstance(choice, dict):
            raise ValueError("Invalid automatic width settings")
        requested = choice.get("requested_mm")
        attempts = choice.get("attempted_mm")
        width = manifest.get("width_mm")
        if (not number(requested) or requested <= 0 or not number(width)
                or not isinstance(attempts, list) or not 1 <= len(attempts) <= len(WIDTH_FACTORS)+1
                or not all(number(w) and w > 0 for w in attempts)
                or attempts[0] < requested or attempts[-1] != width or len(set(attempts)) != len(attempts)):
            raise ValueError("Inconsistent automatic width settings")
        reason = "requested" if requested == width else "expanded"
        if choice.get("reason") != ("disconnected" if len(attempts) > 1 else reason):
            raise ValueError("Inconsistent automatic width reason")
    nominal = manifest.get("diameter_mm")
    changes = manifest.get("input_deltas_mm")
    variants = manifest.get("variants")
    mode = manifest.get("input_mode")
    if (not number(nominal) or nominal <= 0 or mode not in ("diameter", "radius")
            or not isinstance(changes, list) or not isinstance(variants, list)
            or not 1 <= len(changes) == len(variants) <= 20):
        raise ValueError("Incomplete trial settings or mismatched variant count")
    diameters = []
    for index, (change, trial) in enumerate(zip(changes, variants), 1):
        if not isinstance(trial, dict) or not all(map(number, (
                change, trial.get("delta_mm"), trial.get("diameter_mm")))):
            raise ValueError(f"Invalid settings for trial {index:02d}")
        delta = change * (2 if mode == "radius" else 1)
        diameter = nominal + delta
        if (diameter < 0.2 or not isclose(delta, trial["delta_mm"], abs_tol=1e-9, rel_tol=0)
                or not isclose(diameter, trial["diameter_mm"], abs_tol=1e-9, rel_tol=0)
                or any(abs(diameter - other) < 0.01 - 1e-9 for other in diameters)):
            raise ValueError(f"Inconsistent diameter or adjustment for trial {index:02d}")
        diameters.append(diameter)
    if "insert" in manifest:
        saved = manifest["insert"]
        if not isinstance(saved, dict):
            raise ValueError("Invalid insert settings")
        expected = insert_plan(saved.get("id"), saved.get("step_mm"), saved.get("compensation_mm"))
        kind = saved.get("hole_type")
        check_insert_depth(expected, kind, manifest.get("depth_mm"))
        if saved.get("wall_checked") is True:
            expected = checked_insert(expected)
        elif saved.get("wall_checked") is not False:
            raise ValueError("Invalid insert wall check status")
        if (mode != "diameter" or saved != dict(expected, hole_type=kind)
                or not matches(diameters, expected["trial_diameters_mm"], 1e-9)):
            raise ValueError("Insert profile does not match trial settings")
    if "auto_width" in manifest:
        outer = max(nominal, *diameters)/2 + RADIAL_STOCK
        sequence = width_candidates(requested, outer, manifest.get("insert"))
        if attempts != sequence[:len(attempts)]:
            raise ValueError("Inconsistent automatic width sequence")
    if "keep_box_mm" in manifest or "width_search" in manifest:
        width = manifest.get("width_mm")
        if not number(width) or width <= 0 or manifest.get("keep_box_mm") is None:
            raise ValueError("Incomplete protected width settings")
        if "width_search" not in manifest:
            support_options(manifest["keep_box_mm"], None, "auto_width" in manifest)
            return
        search = manifest["width_search"]
        if not isinstance(search, dict) or search.get("limit_percent") is None:
            raise ValueError("Invalid width search")
        limit = search["limit_percent"]
        support_options(manifest["keep_box_mm"], limit, "auto_width" in manifest)
        requested = search.get("requested_mm")
        attempts = search.get("attempted_mm")
        rejected = search.get("rejected")
        retained = search.get("retained_percent")
        if (not number(requested) or requested <= 0 or not number(retained) or retained <= 0
                or not isinstance(attempts, list) or not attempts or not all(map(number, attempts))
                or not isinstance(rejected, list) or len(rejected) != len(attempts)-1):
            raise ValueError("Incomplete width search")
        outer = max(nominal, *diameters)/2 + RADIAL_STOCK
        sequence = search_widths(requested, outer, manifest.get("insert"))
        if (attempts != sequence[:len(attempts)] or attempts[-1] != width or width <= 2*outer
                or any(not isinstance(item, dict) or not number(item.get("width_mm"))
                       or item["width_mm"] != w or not all(isinstance(item.get(k), str) and item[k]
                                                         for k in ("code", "message", "action"))
                       for w, item in zip(attempts, rejected))):
            raise ValueError("Inconsistent width search sequence")
        check_retained(retained, limit)


def plate(trials, output, bed=DEFAULT_BED, gap=DEFAULT_GAP):
    """Package an existing trial run with no dependency on FreeCAD."""
    source = Path(trials)
    raw = (source / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    check_labels(manifest)
    data = dict(schema=1, trials_manifest_sha256=hashlib.sha256(raw).hexdigest())
    if "insert" in manifest:
        data["insert"] = manifest["insert"]
    if "auto_width" in manifest:
        data.update(auto_width=manifest["auto_width"], width_mm=manifest["width_mm"])
    if "keep_box_mm" in manifest:
        data.update(keep_box_mm=manifest["keep_box_mm"], width_mm=manifest["width_mm"])
        if "width_search" in manifest:
            data["width_search"] = manifest["width_search"]
    with new_run(output, data) as tmp:
        data["plate"] = write_plate(source, tmp, manifest["variants"], bed, gap)
    return data


def export(shape, folder, name):
    import Mesh
    step = folder / (name + ".step")
    stl = folder / (name + ".stl")
    # Binary STL stores 32-bit coordinates. A solid mesh can still lose
    # its bore tolerance when translated far from the model origin.
    box = shape.BoundBox
    magnitude = max(map(abs, (box.XMin, box.XMax, box.YMin, box.YMax, box.ZMin, box.ZMax)))
    if 2.0 ** (frexp(magnitude)[1] - 24) > 0.005:
        raise Refusal("stl_precision", "STL precision exceeds 0.005 mm",
                      "Move the model closer to the origin")
    shape.exportStep(str(step))
    # FreeCAD accepts indexed vertices directly. Avoid expanding every
    # triangle into a Python list and welding its vertices a second time.
    mesh = Mesh.Mesh(shape.tessellate(0.005))
    if not mesh.isSolid():
        raise Refusal("open_mesh", "Open mesh, refusing export",
                      "Inspect thin features at the cut boundary and check the mesh in FreeCAD")
    mesh.write(str(stl))
    return dict(step=step.name, stl=stl.name, volume_mm3=shape.Volume,
                step_sha256=digest(step), stl_sha256=digest(stl))


def selected_wall(shape, face):
    if type(face) is not int or not 1 <= face <= len(shape.Faces):
        raise Refusal("invalid_face", "Invalid face index",
                      "Check the face number on the current source with inspect")
    return shape.Faces[face-1]


def prepare(shape, face, width, values, *, auto_width=False, insert=None, boxes=None, search_retained=None):
    """Check the stock needed for the entire trial range before either export."""
    wall = selected_wall(shape, face)
    start, axis, length, radius = bore(wall)
    radii = [radius + delta/2 for delta in values]
    if any(0 < abs(delta) < 0.01 - 1e-9 for delta in values) or any(
        abs(a-b) < 0.01 - 1e-9 for i, a in enumerate(values) for b in values[:i]
    ):
        raise ValueError("Use diameter changes and trial spacing of at least 0.01 mm")
    outer = max(radius, *radii) + RADIAL_STOCK
    if min(radii) < 0.1:
        raise Refusal("small_bore", "Bore too small",
                      "Check that every trial diameter is at least 0.2 mm")
    if not auto_width and search_retained is None and width <= 2*outer:
        raise Refusal("narrow_crop", "Crop too narrow",
                      f"Use a width above {2*outer:g} mm or enable --auto-width")
    point, kind = enough_wall(shape, start, axis, length, radius, outer, wall)
    if insert:
        check_insert_depth(insert, kind, length)
    if boxes:
        blank, choice = protected_crop(shape, (start, axis, length, radius), radii, point, kind, outer,
                                       insert, width, boxes, search_retained)
    elif auto_width:
        blank, choice = adaptive_crop(shape, start, axis, width, outer, insert)
    else:
        with refusal_context(face, [width]):
            blank, choice = crop(shape, start, axis, width), None
    return (start, axis, length, radius), radii, point, blank, kind, choice


def point_settings(point, radius):
    return dict(included_angle_deg=degrees(2*point.half_angle),
                depth_mm=point.height(radius), direction=list(point.direction))


def snapshot_selection(shape, face):
    """Match the selected wall before trusting the STEP reader's face order."""
    selected = bore_record(selected_wall(shape, face), face)
    solid = valid(shape)
    if len(solid.Edges) != len(shape.Edges) or len(solid.Vertexes) != len(shape.Vertexes):
        raise ValueError("Select a standalone solid without extra edges or vertices")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / SOURCE_STEP
        solid.exportStep(str(path))
        raw = read_step_snapshot(path)
    imported = import_step_snapshot(raw)
    if not same_solid(imported, solid, bore(selected_wall(shape, face))[:2]):
        raise ValueError("Source STEP geometry does not match the selected solid")
    hole = resolve_bore(imported, selected)
    return raw, imported, hole["face"]


def insert_options(insert, insert_step, compensation, mode, deltas):
    if insert is None:
        if insert_step is not None or compensation is not None:
            raise ValueError("--insert-step and --compensation require --insert")
        return None
    if mode is not None or deltas is not None:
        raise ValueError("Do not combine --insert with --mode or --deltas")
    return insert_plan(insert, DEFAULT_INSERT_STEP if insert_step is None else insert_step,
                       0. if compensation is None else compensation)


def trial_options(insert, insert_step, compensation, mode, deltas, width, auto_width):
    if type(auto_width) is not bool:
        raise ValueError("auto_width must be a boolean")
    profile = insert_options(insert, insert_step, compensation, mode, deltas)
    if profile:
        if not number(width) or width <= 0:
            raise ValueError("Width must be positive")
        return profile, None
    if deltas is None:
        deltas = "-0.1,0,0.1"
    if mode is None:
        mode = "diameter"
    return None, (deltas, mode, settings(deltas, mode, width))


def prepare_trials(shape, face, width, profile, manual, auto_width, apply=None, *, boxes=None, search_retained=None):
    """Compute the same stock envelope, connected blank and trial settings for both commands."""
    if profile:
        nominal = bore(selected_wall(shape, face))[3] * 2
        deltas = ",".join(str(round(d - nominal, 12)) for d in profile["trial_diameters_mm"])
        mode = "diameter"
        values = settings(deltas, mode, width)
    else:
        deltas, mode, values = manual
    if apply is not None and not 1 <= apply <= len(values):
        raise ValueError("Choose an existing trial number for --apply")
    prepared = prepare(shape, face, width, values, auto_width=auto_width, insert=profile,
                       boxes=boxes, search_retained=search_retained)
    geometry, _, point, _, _, choice = prepared
    start, axis, length, radius = geometry
    data = dict(source_volume_mm3=shape.Volume,
                face=face, diameter_mm=radius*2, start_mm=list(start), axis=list(axis),
                depth_mm=length, width_mm=width, input_mode=mode,
                input_deltas_mm=[float(d) for d in deltas.split(",")])
    if boxes:
        data["keep_box_mm"] = boxes
    if choice:
        data["width_mm"] = choice["attempted_mm"][-1]
        data["auto_width" if auto_width else "width_search"] = choice
    if point:
        data["drill_point"] = point_settings(point, radius)
    return prepared, values, data


def plan(shape, face, width=24., deltas=None, mode=None, *,
         insert=None, insert_step=None, compensation=None, auto_width=False, keep_box=None, search_retained=None):
    """Preview a STEP path or desktop shape. Only a constrained search preflights resizes."""
    boxes = support_options(keep_box, search_retained, auto_width)
    profile, manual = trial_options(insert, insert_step, compensation, mode, deltas, width, auto_width)
    with refusal_context(face):
        if type(face) is not int or face < 1:
            raise Refusal("invalid_face", "Invalid face index",
                          "Check the face number on the current source with inspect")
        if isinstance(shape, (str, Path)):
            shape = load_step(shape)
        else:
            cad()
            shape = valid(shape)
        prepared, _, data = prepare_trials(shape, face, width, profile, manual, auto_width,
                                           boxes=boxes, search_retained=search_retained)
    return plan_details(prepared, profile, data)


def plan_details(prepared, profile, details):
    data = details.copy()
    _, radii, _, blank, kind, _ = prepared
    volume = blank.Volume
    data.update(hole_type=kind, trial_diameters_mm=[r*2 for r in radii],
                blank_volume_mm3=volume, retained_percent=100*volume/data["source_volume_mm3"],
                checked=["bore", "radial_stock", "crop_connectivity"],
                unchecked=["resize", "mesh", "printer_fit"], generation_guaranteed=False)
    if profile:
        data["insert"] = dict(profile, hole_type=kind)
        data["checked"].append("insert_depth")
        data["unchecked"].append("insert_walls")
    if "keep_box_mm" in data:
        data["checked"].append("support_boxes")
        data["unchecked"].insert(0, "step_roundtrip")
    if "width_search" in data:
        data["checked"].extend(["retained_limit", "resize"])
        data["unchecked"].remove("resize")
        if profile:
            data["insert"] = checked_insert(data["insert"])
            data["checked"].append("insert_walls")
            data["unchecked"].remove("insert_walls")
    return data


def generate(shape, face, output, width=24., deltas=None, mode=None,
             apply=None, source_hash=None, *, bed=None, gap=DEFAULT_GAP, snapshot=False,
             insert=None, insert_step=None, compensation=None, auto_width=False,
             max_retained=None, keep_box=None, search_retained=None, _revision=None):
    """Export trials. A desktop output chooser may review copies and return None to cancel."""
    boxes = support_options(keep_box, search_retained, auto_width, max_retained)
    if max_retained is not None and (not number(max_retained) or not 0 < max_retained <= 100):
        raise ValueError("Use a maximum retained volume percentage above 0 and at most 100")
    profile, manual = trial_options(insert, insert_step, compensation, mode, deltas, width, auto_width)
    cad()
    selected_face = face
    with refusal_context(selected_face):
        if snapshot:
            if source_hash is not None:
                raise ValueError("A snapshot supplies its own source hash")
            raw, shape, face = snapshot_selection(shape, face)
            source_hash = hashlib.sha256(raw).hexdigest()
        else:
            shape = valid(shape)
        prepared, values, details = prepare_trials(shape, face, width, profile, manual, auto_width, apply,
                                                   boxes=boxes, search_retained=search_retained)
    geometry, radii, point, blank, kind, choice = prepared
    attempted = choice["attempted_mm"] if choice else [width]
    outer = max(geometry[3], *radii) + RADIAL_STOCK
    with refusal_context(selected_face, attempted):
        if max_retained is not None:
            retained = 100 * blank.Volume / details["source_volume_mm3"]
            check_retained(retained, max_retained)
            details["max_retained_percent"] = max_retained
        if callable(output):
            output = output(shape.copy(), blank.copy(), plan_details(prepared, profile, details))
            if output is None:
                return None
        data = dict(schema=1, freecad_version=".".join(App.Version()[:3]),
                    source_sha256=source_hash, resize_method=RESIZE_METHOD, **details, variants=[])
        if _revision is not None:
            data["revision"] = _revision
        if profile:
            data["insert"] = checked_insert(dict(profile, hole_type=kind))
        with new_run(output, data) as tmp:
            if snapshot:
                with (tmp / SOURCE_STEP).open("xb") as saved:
                    saved.write(raw)
                data.update(source_step=SOURCE_STEP, selected_face=selected_face)
            nominal = None
            if not boxes and not profile and apply is None and len(radii) == 3 and geometry[3] in radii:
                # Only share triangles created on this isolated copy, within this run.
                blank = blank.copy()
                nominal = export(blank, tmp, f"{radii.index(geometry[3]) + 1:02d}")
            for i, (delta, new) in enumerate(zip(values, radii), 1):
                label = f"{i:02d}"
                if nominal is not None:
                    if new == geometry[3]:
                        data["variants"].append(dict(id=label, diameter_mm=new*2, delta_mm=delta, **nominal))
                        if point:
                            data["variants"][-1]["point_depth_mm"] = point.height(new)
                        continue
                    coupon = resize(blank, *geometry, new, point, reuse=True)
                elif boxes:
                    coupon, full = protected_trial(shape, blank, geometry, new, point, data.get("insert"),
                                                   i == apply, outer, kind, boxes)
                else:
                    coupon, full = resize_trial(shape, blank, geometry, new, point, data.get("insert"), i == apply)
                data["variants"].append(dict(id=label, diameter_mm=new*2, delta_mm=delta,
                                             **export(coupon, tmp, label)))
                if boxes:
                    confirm_step(tmp, data["variants"][-1], coupon, geometry, new, outer,
                                 kind, point, boxes, data.get("insert"))
                if point:
                    data["variants"][-1]["point_depth_mm"] = point.height(new)
                if i == apply:
                    data["full_part"] = dict(id=label, **export(full, tmp, "full-" + label))
                    confirm_step(tmp, data["full_part"], full, geometry, new, outer,
                                 kind, point, boxes, data.get("insert"))
            if bed is not None:
                data["plate"] = write_plate(tmp, tmp, data["variants"], bed, gap)
        return data


def matches(actual, expected, tol=1e-6):
    if isinstance(expected, list):
        return (isinstance(actual, list) and len(actual) == len(expected)
                and all(matches(a, b, tol) for a, b in zip(actual, expected)))
    return number(actual) and isclose(actual, expected, abs_tol=tol, rel_tol=0)


def same_halves(saved, expected, start, axis):
    """Recover a failed whole-body intersection by splitting through the bore."""
    u, v = crop_axes(axis)
    d = max(s.BoundBox.DiagonalLength for s in (saved, expected)) + 1
    base = start - axis*d
    total_a = total_b = 0.
    for side in (-1, 1):
        corners = [base + (u*(side*x) + v*y)*d for x, y in ((0,-1), (1,-1), (1,1), (0,1))]
        prism = Part.Face(Part.makePolygon(corners + corners[:1])).extrude(axis*(2*d))
        a, b = (s.common(prism) for s in (saved, expected))
        if any(s.isNull() or not s.isValid() or not s.Solids or s.Volume <= 0 for s in (a, b)):
            return False
        total_a += a.Volume
        total_b += b.Volume
        if not matches(a.Volume, b.Volume):
            return False
        common = a.common(b)
        if (common.isNull() or not common.isValid() or not common.Solids
                or not matches(common.Volume, a.Volume) or not matches(common.Volume, b.Volume)):
            return False
        for difference in (a.cut(b), b.cut(a)):
            if (difference.isNull() or not difference.isValid()
                    or difference.Solids or not matches(difference.Volume, 0)):
                return False
    return matches(total_a, saved.Volume) and matches(total_b, expected.Volume)


def same_solid(saved, expected, split=None):
    # Equal volumes alone miss moved holes and changes outside the crop.
    if not matches(saved.Volume, expected.Volume):
        return False
    common = saved.common(expected)
    if not common.isNull() and common.isValid() and common.Solids:
        return matches(common.Volume, expected.Volume) and matches(common.Volume, saved.Volume)
    # Some STEP seams yield an invalid or empty common even against an exact
    # copy. Never retry an actual volume discrepancy or partial intersection.
    return split is not None and same_halves(saved, expected, *split)


def confirm_step(folder, item, shape, geometry, radius, outer, kind, point, boxes, insert):
    """Keep the staged files private until the STEP itself has been checked."""
    saved = load_step(folder / item["step"])
    if not same_solid(saved, shape, geometry[:2]):
        raise Refusal("step_roundtrip", f"Cannot confirm {item['step']} after reopening",
                      "Check the source STEP and try another width before printing")
    check_guarded_solid(saved, (*geometry[:3], radius), outer, kind, point, boxes or (), item["step"])
    if insert:
        check_insert_wall(saved, geometry, radius, insert, item["step"])


def matching_bores(shape, record):
    return [h for h in candidates(shape)
            if matches(record.get("axis"), h["axis"], 1e-8)
            and all(matches(record.get(k), h[k]) for k in ("start_mm", "depth_mm", "diameter_mm"))]


def resolve_bore(shape, record):
    # Face numbers may change on import, and several holes can share a diameter.
    holes = matching_bores(shape, record)
    if len(holes) != 1:
        raise ValueError("Expected exactly one bore matching the recorded origin, axis, depth and diameter")
    return holes[0]


def legacy_mesh_matches(raw_source, record, values, trial, saved, coupon, scratch):
    """Reproduce an older triangulation only on a disposable, verified import."""
    source = import_step_snapshot(raw_source)
    face = resolve_bore(source, record)["face"]
    boxes = record.get("keep_box_mm")
    geometry, radii, point, blank, _, _ = prepare(source, face, record["width_mm"], values, boxes=boxes)
    new = radii[trial-1]
    if new == geometry[3]:
        return False  # Unchanged trials have always used a plain copy.
    if boxes:
        blank = blank.copy()  # Historical protected_trial used its own blank.
    before, source_volume = blank.Volume, source.Volume
    cut, expected = resize_cut(blank, *geometry, new, point)
    legacy = valid(cut.removeSplitter())
    if (not matches(blank.Volume, before) or not matches(source.Volume, source_volume)
            or not isclose(legacy.Volume - before, expected, rel_tol=1e-6, abs_tol=1e-6)
            or not same_solid(legacy, saved) or not same_solid(legacy, coupon)):
        return False
    rebuilt = export(legacy, scratch, "legacy")
    return rebuilt["stl_sha256"] == record["variants"][trial-1]["stl_sha256"]


def apply(source, trials, output, trial, *, expected_manifest_hash=None):
    """Rebuild a printed coupon before changing the full source solid."""
    folder = Path(trials)
    raw = (folder / "manifest.json").read_bytes()
    manifest_hash = hashlib.sha256(raw).hexdigest()
    if expected_manifest_hash is not None and manifest_hash != expected_manifest_hash:
        raise ValueError("Trial manifest changed during selection. Reopen the trial folder")
    record = json.loads(raw)
    check_labels(record)
    if "resize_method" in record and record["resize_method"] != RESIZE_METHOD:
        raise ValueError("Unknown trial resize method")
    variants = record["variants"]
    if type(trial) is not int or not 1 <= trial <= len(variants):
        raise ValueError("Choose an existing trial number for --trial")
    if not record.get("source_sha256"):
        raise ValueError("Apply requires a CLI run or a macro run saved with source.step")
    raw_source = read_step_snapshot(source)
    source_hash = hashlib.sha256(raw_source).hexdigest()
    if source_hash != record["source_sha256"]:
        raise ValueError("Source STEP hash mismatch. Use the original STEP file")
    width, face = record.get("width_mm"), record.get("face")
    if (not number(width) or width <= 0 or type(face) is not int or face < 1
            or not isinstance(record.get("freecad_version"), str) or not record["freecad_version"]):
        raise ValueError("Incomplete trial settings")
    for index, item in enumerate(variants, 1):
        label = f"{index:02d}"
        if (item.get("id") != label or item.get("stl") != label + ".stl"
                or item.get("step") != label + ".step"):
            raise ValueError(f"Expected trial {label} and its original numbered STEP and STL files")
    chosen = variants[trial-1]
    label = chosen["id"]
    trial_step = folder / chosen["step"]
    trial_mesh_path = folder / chosen["stl"]
    if not trial_step.is_file():
        raise ValueError(f"Missing STEP for trial {label}")
    raw_step = read_step_snapshot(trial_step)
    if hashlib.sha256(raw_step).hexdigest() != chosen.get("step_sha256"):
        raise ValueError(f"STEP hash mismatch for trial {label}")
    if not trial_mesh_path.is_file() or digest(trial_mesh_path) != chosen.get("stl_sha256"):
        raise ValueError(f"Missing file or STL hash mismatch for trial {label}")

    with refusal_context(face):
        shape = import_step_snapshot(raw_source)
        legacy_source = raw_source if "resize_method" not in record else None
        del raw_source
        if not matches(record.get("source_volume_mm3"), shape.Volume):
            raise ValueError("Source volume does not match the trial run")
        hole = resolve_bore(shape, record)
        mode, changes = record["input_mode"], record["input_deltas_mm"]
        values = settings(",".join(map(str, changes)), mode, width)
        boxes = record.get("keep_box_mm")
        geometry, radii, point, blank, kind, _ = prepare(shape, hole["face"], width, values, boxes=boxes)
    with refusal_context(face, [width]):
        new = radii[trial-1]
        data = dict(schema=1, freecad_version=".".join(App.Version()[:3]),
                    source_sha256=source_hash, source_volume_mm3=shape.Volume,
                    trials_manifest_sha256=manifest_hash, recorded_face=face,
                    width_mm=width, input_mode=mode, input_deltas_mm=changes, **hole)
        if "auto_width" in record:
            data["auto_width"] = record["auto_width"]
        if "max_retained_percent" in record:
            check_retained(100 * blank.Volume / shape.Volume, record["max_retained_percent"])
            data["max_retained_percent"] = record["max_retained_percent"]
        if boxes:
            data["keep_box_mm"] = boxes
            if "width_search" in record:
                retained = 100 * blank.Volume / shape.Volume
                search = record["width_search"]
                check_retained(retained, search["limit_percent"])
                if not matches(retained, search["retained_percent"]):
                    raise ValueError("Retained volume does not match the recorded width search")
                data["width_search"] = search
        if "insert" in record:
            plan = record["insert"]
            if plan["hole_type"] != kind:
                raise ValueError("Insert hole type does not match the source")
            check_insert_depth(plan, kind, geometry[2])
            # Legacy profiles had wall_checked=false. Always test the selected
            # geometry, regardless of whether generation already checked its wall.
            data["insert"] = checked_insert(plan)
        selected = {k: chosen[k] for k in ("id", "step", "stl", "step_sha256", "stl_sha256",
                                            "delta_mm", "diameter_mm")}
        if point:
            expected = point_settings(point, geometry[3])
            tip = record.get("drill_point")
            if (not isinstance(tip, dict) or any(not matches(tip.get(k), v) for k, v in expected.items())
                    or any(not matches(item.get("point_depth_mm"), point.height(r))
                           for item, r in zip(variants, radii))):
                raise ValueError("Drill point settings do not match the source")
            data["drill_point"] = expected
            selected["point_depth_mm"] = point.height(new)
        elif "drill_point" in record or any("point_depth_mm" in item for item in variants):
            raise ValueError("Unexpected drill point settings")

        outer = max(geometry[3], *radii) + RADIAL_STOCK
        if boxes:
            coupon, full = protected_trial(shape, blank, geometry, new, point, data.get("insert"),
                                           True, outer, kind, boxes)
        else:
            coupon, full = resize_trial(shape, blank, geometry, new, point, data.get("insert"), True)
        saved = import_step_snapshot(raw_step)
        if not matches(chosen.get("volume_mm3"), coupon.Volume) or not same_solid(saved, coupon, geometry[:2]):
            raise ValueError(f"Trial {label} STEP geometry does not match the reconstructed coupon")
        if "insert" in data:
            check_insert_wall(saved, geometry, new, data["insert"], "saved coupon")
        if boxes:
            check_support(saved, boxes, "saved coupon")
        selected["volume_mm3"] = coupon.Volume
        data["selected_trial"] = selected
        with new_run(output, data) as tmp:
            with TemporaryDirectory(dir=tmp) as scratch:
                rebuilt = export(coupon, Path(scratch), label)
                # A copy can change the triangulation of a planar face.
                # Only unversioned series allow a second exact hash check.
                if rebuilt["stl_sha256"] != chosen["stl_sha256"]:
                    if legacy_source is None or not legacy_mesh_matches(
                            legacy_source, record, values, trial, saved, coupon, Path(scratch)):
                        raise ValueError(f"Trial {label} STL differs from the reconstructed coupon")
            data["full_part"] = dict(id=label, **export(full, tmp, "full-" + label))
            confirm_step(tmp, data["full_part"], full, geometry, new, outer,
                         kind, point, boxes, data.get("insert"))
        return data


def revision_options(record, diameter, shift):
    """Carry targets, not the changes relative to a possibly different pilot."""
    search = record.get("width_search", {})
    width = record.get("auto_width", search).get("requested_mm", record["width_mm"])
    options = dict(width=width, auto_width="auto_width" in record,
                   max_retained=record.get("max_retained_percent"),
                   search_retained=search.get("limit_percent"))
    if "keep_box_mm" in record:
        options["keep_box"] = [[x+d for x, d in zip(box, shift*2)] for box in record["keep_box_mm"]]
    if "insert" in record:
        profile = record["insert"]
        options.update(insert=profile["id"], insert_step=profile["step_mm"],
                       compensation=profile["compensation_mm"])
    else:
        mode = record["input_mode"]
        scale = 2 if mode == "radius" else 1
        deltas = [round(v["diameter_mm"] - diameter, 12)/scale for v in record["variants"]]
        options.update(mode=mode, deltas=",".join(map(str, deltas)))
    if "plate" in record:
        options.update(bed=record["plate"]["bed_mm"], gap=record["plate"]["gap_mm"])
    return options


def revision_candidates(shape, previous, blank, record):
    """Compare local solids at the same width, translating only the bore start."""
    for hole in candidates(shape):
        if not matches(hole["axis"], previous["axis"], 1e-8):
            continue
        same_size = all(matches(hole[k], previous[k]) for k in ("diameter_mm", "depth_mm"))
        if not same_size and not matches(hole["start_mm"], previous["start_mm"]):
            continue
        start = App.Vector(*hole["start_mm"])
        shift = start - App.Vector(*previous["start_mm"])
        options = revision_options(record, hole["diameter_mm"], list(shift))
        item = dict(hole, shift_mm=list(shift), options=options)
        try:
            local = crop(shape.copy(), start, App.Vector(*hole["axis"]), record["width_mm"])
        except Refusal as error:
            item["refusal"] = str(error)
        else:
            local.translate(-shift)
            common = local.common(blank)
            if common.isNull() or not common.isValid():
                raise ValueError("Cannot compare material around the bore")
            removed = blank.Volume - common.Volume
            added = local.Volume - common.Volume
            if min(removed, added) < -1e-6:
                raise ValueError("Inconsistent intersection volume around the bore")
            item.update(removed_mm3=max(0., removed), added_mm3=max(0., added),
                        same_local_solid=matches(removed, 0) and matches(added, 0))
        yield item


def revise(source, trials, step, output=None, *, face=None, confirm=None):
    """Review another STEP revision or confirm one candidate for fresh trials."""
    if sum(x is not None for x in (output, face, confirm)) not in (0, 3):
        raise ValueError("Review first, then give a new folder, --face and its --confirm code together")
    folder = Path(trials)
    if output is not None and folder.resolve() in Path(output).resolve().parents:
        raise ValueError("Choose a folder outside the previous trial run")
    raw = (folder / "manifest.json").read_bytes()
    record = json.loads(raw)
    check_labels(record)
    if any(item.get("id") != f"{i:02d}" for i, item in enumerate(record["variants"], 1)):
        raise ValueError("Expected the original trial numbers in order")
    original = read_step_snapshot(source)
    old_hash = hashlib.sha256(original).hexdigest()
    if old_hash != record.get("source_sha256"):
        raise ValueError("Source STEP hash mismatch. Use the original STEP file or saved source.step")
    updated = read_step_snapshot(step)
    source_hash = hashlib.sha256(updated).hexdigest()
    if source_hash == old_hash:
        raise ValueError("Choose a changed STEP file for a new revision")
    old = import_step_snapshot(original)
    if not matches(record.get("source_volume_mm3"), old.Volume):
        raise ValueError("Source volume does not match the trial run")
    previous = resolve_bore(old, record)
    width = record.get("width_mm")
    if not number(width) or width <= 0:
        raise ValueError("Invalid previous crop width")
    blank = crop(old, App.Vector(*previous["start_mm"]), App.Vector(*previous["axis"]), width)
    shape = import_step_snapshot(updated)
    choices = list(revision_candidates(shape, previous, blank, record))
    if not choices:
        raise ValueError("No comparable bore. Inspect the new STEP and generate an independent trial set")
    review = dict(previous_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                  previous_source_sha256=old_hash, source_sha256=source_hash,
                  previous_bore=previous, comparison_width_mm=width,
                  trial_diameters_mm=[v["diameter_mm"] for v in record["variants"]],
                  ambiguous=len(choices) > 1, candidates=choices)
    # Bind each confirmation to the complete comparison, including import order.
    key = hashlib.sha256(json.dumps(review, sort_keys=True, allow_nan=False).encode()).digest()
    for item in choices:
        if "refusal" not in item:
            item["confirm"] = hashlib.sha256(key + str(item["face"]).encode()).hexdigest()[:16]
    if output is None:
        review["next"] = ("Even a single candidate with an identical crop can be a different bore. "
                          "Check the position, opening direction and supports in CAD. "
                          "If you can identify the intended bore, repeat with a new folder, "
                          "--face N and its --confirm code. Test fit again before apply.")
        return review
    for item in choices:
        if type(face) is int and item["face"] == face and item.get("confirm") == confirm:
            review["confirmed"] = item
            del review["candidates"]
            return generate(shape, face, output, source_hash=source_hash, _revision=review, **item["options"])
    raise ValueError("Face or confirmation does not match. Review the current revision again")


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


class _StoreOnce(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if option_string is not None:
            seen = vars(namespace).setdefault("_seen_options", set())
            if self.dest in seen:
                raise argparse.ArgumentError(self, "may only be specified once")
            seen.add(self.dest)
        setattr(namespace, self.dest, self.const if self.nargs == 0 else values)


class _CommandParser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Leave repeatable actions such as --keep-box (append) to argparse.
        self.register("action", None, _StoreOnce)
        self.register("action", "store", _StoreOnce)
        self.register("action", "store_true", partial(_StoreOnce, nargs=0, const=True, default=False))


def main():
    parser = _CommandParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sample").add_argument("folder")
    sub.add_parser("inspect").add_argument("step")
    sub.add_parser("inserts", help="list heat-set insert profiles and dimensions in mm")
    compare = sub.add_parser("fit", help="compare coupon and full-part verdicts without FreeCAD")
    compare.add_argument("trials", help="original trial folder containing manifest.json")
    compare.add_argument("log", help="completed fit-log.csv")
    compare.add_argument("--json", action="store_true", help="emit a machine-readable report")
    gen = sub.add_parser("generate")
    gen.add_argument("step")
    gen.add_argument("output")
    preview = sub.add_parser("plan", help="check stock and preview the crop without exporting")
    preview.add_argument("step")
    for command in (gen, preview):
        command.add_argument("--face", type=int, required=True)
        command.add_argument("--width", type=float, default=24.)
        command.add_argument("--auto-width", action="store_true",
                             help="adapt the preferred width (default 24 mm) to the bore and connected stock")
        command.add_argument("--keep-box", type=float, nargs=6, action="append",
                             metavar=("XMIN", "YMIN", "ZMIN", "XMAX", "YMAX", "ZMAX"),
                             help="require this solid support box in model mm (repeatable)")
        command.add_argument("--search-retained", type=float, metavar="PERCENT",
                             help="try nearby widths below or at this blank volume cap, requires --keep-box")
        command.add_argument("--mode", choices=("radius", "diameter"))
        command.add_argument("--deltas")
        command.add_argument("--insert", choices=tuple(INSERTS),
                             help="test three pilot diameters for an exact heat-set insert")
        command.add_argument("--insert-step", type=float, help="experimental diameter spacing in mm (default 0.1)")
        command.add_argument("--compensation", type=float,
                             help="signed diameter correction in mm, positive enlarges all trials (default 0)")
    gen.add_argument("--max-retained", type=float,
                     help="reject a crop above this percentage of source volume before resizing")
    gen.add_argument("--apply", type=int)
    gen.add_argument("--plate", action="store_true", help="include a 3MF plate of the trial coupons")
    revision = sub.add_parser("revise", help="compare a changed STEP and confirm a bore for new trials")
    revision.add_argument("source", help="original STEP or saved macro source.step")
    revision.add_argument("trials", help="previous trial folder")
    revision.add_argument("step", help="changed STEP")
    revision.add_argument("output", nargs="?", help="new trial folder (omit for review)")
    revision.add_argument("--face", type=int, help="reviewed face in the changed STEP")
    revision.add_argument("--confirm", help="confirmation code for this candidate from review")
    replay = sub.add_parser("apply", help="apply a printed trial to its source STEP")
    replay.add_argument("step", help="original source STEP or saved macro source.step")
    replay.add_argument("trials", help="original trial folder")
    replay.add_argument("output", help="new folder for the adjusted full part")
    replay.add_argument("--trial", type=int, required=True, help="one-based printed trial number")
    pack = sub.add_parser("plate", help="pack an existing trial run without FreeCAD")
    pack.add_argument("trials", help="folder with manifest.json and original numbered STLs")
    pack.add_argument("output", help="new folder for plate.3mf and manifest.json")
    for command in (gen, pack):
        command.add_argument("--bed", type=float, nargs=2, metavar=("X", "Y"),
                             help="usable plate width and depth in mm (default 220 220)")
        command.add_argument("--gap", type=float, help="minimum trial separation in mm (default 5)")
    args = parser.parse_args()
    if args.command == "fit":
        import fit
        try:
            report = fit.evaluate(args.trials, args.log)
        except (ValueError, OSError) as exc:
            compare.error(str(exc))
        output = json.dumps(report, indent=2, allow_nan=False) if args.json else fit.render(report)
        try:
            print(output)
        except UnicodeEncodeError:
            print(output.encode("ascii", errors="backslashreplace").decode("ascii"))
        sys.exit(report["exit_code"])
    if args.command == "sample":
        result = sample(args.folder)
    elif args.command == "inserts":
        result = INSERTS
    elif args.command == "inspect":
        result = list(candidates(load_step(args.step)))
    elif args.command == "plan":
        result = plan(args.step, args.face, args.width, args.deltas, args.mode, insert=args.insert,
                      insert_step=args.insert_step, compensation=args.compensation, auto_width=args.auto_width,
                      keep_box=args.keep_box, search_retained=args.search_retained)
    elif args.command == "apply":
        result = apply(args.step, args.trials, args.output, args.trial)
    elif args.command == "revise":
        result = revise(args.source, args.trials, args.step, args.output, face=args.face, confirm=args.confirm)
    elif args.command == "plate":
        result = plate(args.trials, args.output, args.bed or DEFAULT_BED,
                       DEFAULT_GAP if args.gap is None else args.gap)
    else:
        if not args.plate and (args.bed is not None or args.gap is not None):
            parser.error("include --plate to use --bed or --gap with generate")
        insert_options(args.insert, args.insert_step, args.compensation, args.mode, args.deltas)
        raw_source = read_step_snapshot(args.step)
        with refusal_context(args.face):
            shape = import_step_snapshot(raw_source)
        result = generate(shape, args.face, args.output, args.width,
                          args.deltas, args.mode, args.apply, hashlib.sha256(raw_source).hexdigest(),
                          insert=args.insert, insert_step=args.insert_step, compensation=args.compensation,
                          auto_width=args.auto_width, max_retained=args.max_retained,
                          keep_box=args.keep_box, search_retained=args.search_retained,
                          bed=(args.bed or DEFAULT_BED) if args.plate else None,
                          gap=DEFAULT_GAP if args.gap is None else args.gap)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"RibCut error: {error_text(exc)}")
