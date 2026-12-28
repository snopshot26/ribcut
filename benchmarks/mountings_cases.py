"""Small CAD reproductions for mountings.csv, including two unobserved refusals.

Run python benchmarks/mountings_cases.py without a corpus. Results depend on
the CAD kernel. The two-hole cases compare opposite sides of a neighbouring
cylinder's seam after a STEP round trip. The baseline is FreeCAD 1.1.3,
OCCT 7.9.2 and RibCut 8f35d38. A newer engine may fix the volume refusal.
"""

import tempfile
from pathlib import Path

from mountings import rc, trial


def cases():
    part, v = rc.Part, rc.App.Vector
    plate = part.makeBox(12, 12, 6, v(-6, -6, 0))
    hole = part.makeCylinder(2, 6)
    through = plate.cut(hole)
    yield "step", through.cut(part.makeCylinder(3, 2))
    yield "insufficient_wall", part.makeCylinder(2.3, 6).cut(hole)
    yield "unsupported_end", through.cut(part.makeCone(3, 2, 1))

    # The upper arm sits above the bore. Their bridge lies beyond the largest
    # attempted half-width (24 mm), so no square can produce one solid.
    lower = part.makeBox(12, 36, 6, v(-6, -6, 0))
    upper = part.makeBox(12, 36, 3, v(-6, -6, 10))
    bridge = part.makeBox(12, 3, 4, v(-6, 27, 6))
    yield "disconnected_crop", lower.fuse(bridge).fuse(upper).cut(hole)

    plate = part.makeBox(40, 16, 6, v(-20, -8, 0)).cut(part.makeCylinder(3, 6))
    for offset, name in ((12, "volume_mismatch"), (-12, "mirror")):
        yield name, plate.cut(part.makeCylinder(2, 6, v(offset, 0, 0)))


def inspect_blank(shape, face):
    # Keep the measured volume as a number before calling removeSplitter.
    # On affected builds the input to this operation can itself change.
    blank = rc.prepare(shape, face, 24, [-0.1, 0, 0.1], auto_width=True)[3]
    before = blank.Volume
    refined = blank.removeSplitter()
    return f"{before:.9f} {blank.Volume:.9f} {refined.Volume:.9f}"


def main():
    rc.cad()
    print("case face plan generate reopen blank_before_mm3 blank_after_mm3 refined_mm3")
    with tempfile.TemporaryDirectory() as folder:
        for name, shape in cases():
            path = Path(folder) / f"{name}.step"
            shape.exportStep(str(path))
            solid = rc.load_step(path)
            (hole,) = (
                h for h in rc.candidates(solid) if rc.matches(h["diameter_mm"], 4)
            )
            row = trial(path, hole)
            readings = "- - -"
            if name in ("volume_mismatch", "mirror"):
                readings = inspect_blank(solid, hole["face"])
            print(
                name,
                hole["face"],
                row["plan"],
                row["generate"],
                row["reopen"] or "-",
                readings,
            )


if __name__ == "__main__":
    main()
