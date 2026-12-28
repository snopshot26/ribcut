"""Repeat all 31 candidate faces on six Mountings parts, one face at a time.

Run python benchmarks/mountings.py CACHE OUTPUT.csv with the STEP cache from
corpus.py. The six first faces are controls. Never pool the 25 additional
observations with the historical first-face scores. Dimensions are in mm.

Roles and end profiles are manual annotations of these particular inputs.
Plate, foot, flange and bracket patterns are potential mounting fasteners.
A clamp screw crosses a split. The central passage has a different function.
Neither the intended fastener nor suitability for an insert is established.
"""

import argparse
import csv
import hashlib
import math
import sys
import tempfile
from pathlib import Path

from funnel import HERE, read_table

sys.path.insert(0, str(HERE.parent))
import ribcut as rc  # noqa: E402


# Pin CAD face order as well as the input bytes. Each group shares a role,
# diameter and rim profile. A chamfer is a truncated cone, not a drill point.
GROUPS = {
    "209.step": [((23, 24, 25, 26, 27), 5.5, "plate", "two_chamfers")],
    "210.step": [((1, 20, 21, 22, 23), 5.5, "plate", "two_chamfers")],
    "215.step": [
        ((7, 29), 4, "clamp_screw", "one_chamfer"),
        ((26, 31), 5.5, "flange", "two_chamfers"),
    ],
    "216.step": [
        ((7, 23), 7, "clamp_screw", "one_chamfer"),
        ((19, 20), 5.5, "foot", "one_chamfer"),
    ],
    "219.step": [
        ((7,), 10.2, "central_passage", "plain_through"),
        ((8, 9, 10, 11), 3.4, "bracket_front", "drill_point"),
        ((12, 13, 14, 15), 4.5, "bracket_top", "drill_point"),
    ],
    "222.step": [((8, 11, 12, 13), 3.4, "flange", "one_chamfer")],
}


def rejection(error):
    """Classify only known refusals from the baseline engine."""
    for prefix, reason in (
        ("Stepped or counterbored hole", "step"),
        ("Interrupted wall or less than", "insufficient_wall"),
        ("No connected crop at attempted widths", "disconnected_crop"),
        ("Expected a complete coaxial drill point", "unsupported_end"),
        ("Unexpected volume change after resizing", "volume_mismatch"),
    ):
        if str(error).startswith(prefix):
            return reason
    raise error


def reopen(output, report, hole, preview):
    """Check corpus.py invariants and identify the same bore by origin and axis."""
    import Mesh

    rc.check_labels(report)
    if (
        report["face"] != hole["face"]
        or report["auto_width"] != preview["auto_width"]
        or len(report["variants"]) != 3
    ):
        raise ValueError("Export differs from plan")
    for variant, delta, diameter in zip(
        report["variants"], (-0.1, 0, 0.1), preview["trial_diameters_mm"], strict=True
    ):
        if not rc.matches(variant["diameter_mm"], diameter) or not rc.matches(
            diameter, hole["diameter_mm"] + delta
        ):
            raise ValueError("Wrong trial diameter")
        solid = rc.load_step(output / variant["step"])
        rc.resolve_bore(solid, dict(hole, diameter_mm=diameter))
        if not math.isclose(
            solid.Volume, variant["volume_mm3"], rel_tol=1e-6, abs_tol=1e-6
        ):
            raise ValueError("Reopened STEP volume mismatch")
        if not Mesh.Mesh(str(output / variant["stl"])).isSolid():
            raise ValueError("Reopened STL is not closed")


def trial(path, hole):
    """Use separate imports for plan and generate, even after a rejected plan."""
    face = hole["face"]
    row = dict(
        plan="ok", attempted_mm="", retained_percent="", generate="ok", reopen=""
    )
    shape = rc.load_step(path)
    try:
        preview = rc.plan(shape, face, auto_width=True)
    except ValueError as error:
        row["plan"] = rejection(error)
        preview = None
    else:
        if preview["face"] != face:
            raise ValueError("Plan changed face")
        row["attempted_mm"] = " ".join(
            f"{w:g}" for w in preview["auto_width"]["attempted_mm"]
        )
        row["retained_percent"] = round(preview["retained_percent"], 4)

    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "trials"
        shape = rc.load_step(path)
        try:
            report = rc.generate(shape, face, output, auto_width=True)
        except ValueError as error:
            row["generate"] = rejection(error)
            if output.exists() or (preview is None and row["generate"] != row["plan"]):
                raise RuntimeError(f"{path.name} Face{face}: inconsistent refusal")
        else:
            if preview is None:
                raise RuntimeError(f"{path.name} Face{face}: rejected plan exported")
            reopen(output, report, hole, preview)
            row["reopen"] = "ok"
    return row


def vector(values):
    return " ".join(f"{round(v, 6) or 0:g}" for v in values)


def audit(cache):
    parts = read_table(HERE / "parts.csv", "file path sha256")
    recorded = read_table(
        HERE / "adaptive.csv",
        "file candidates face diameter_mm status width_mm reason",
    )
    for name, groups in GROUPS.items():
        path = cache / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != parts[name]["sha256"]:
            raise ValueError(f"{name}: SHA-256 mismatch")
        annotations = {i: (d, role, ends) for ids, d, role, ends in groups for i in ids}
        holes = list(rc.candidates(rc.load_step(path)))
        if (
            [h["face"] for h in holes] != sorted(annotations)
            or len(holes) != int(recorded[name]["candidates"])
            or holes[0]["face"] != int(recorded[name]["face"])
        ):
            raise ValueError(f"{name}: candidate list changed")
        for index, hole in enumerate(holes):
            face = hole["face"]
            diameter, role, ends = annotations[face]
            if not rc.matches(hole["diameter_mm"], diameter):
                raise ValueError(f"{name} Face{face}: diameter changed")
            yield dict(
                file=name,
                face=face,
                sample="extra" if index else "first",
                role=role,
                diameter_mm=diameter,
                depth_mm=round(hole["depth_mm"], 6),
                start_mm=vector(hole["start_mm"]),
                axis=vector(hole["axis"]),
                ends=ends,
                **trial(path, hole),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(audit(args.cache))
    with args.output.open("x", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
