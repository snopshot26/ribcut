"""Compare protected 24 mm crops with a bounded search on pinned STEP shapes."""

import argparse
import csv
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import fetch, repeat
else:
    import fetch
    import repeat
import ribcut as rc


COLUMNS = (
    "id family split face cap_percent fixed_status fixed_percent search_status "
    "width_mm retained_percent saved_pp attempts_mm reopened"
).split()


def trial(cache, row, cap):
    record = dict(
        id=row["id"],
        family=row["family"],
        split=row["split"],
        face=row["face"],
        cap_percent=cap,
        reopened=0,
    )
    source = fetch.load(cache, row)
    face = int(row["face"])
    patch = fetch.box(row)
    boxes = [[*fetch.vector(row["box_min_mm"]), *fetch.vector(row["box_max_mm"])]]
    hole = rc.bore_record(rc.selected_wall(source, face), face)
    if not repeat.check_patch(source, patch)[0]:
        raise ValueError("support missing from source")
    fixed = None
    try:
        fixed = rc.plan(source, face, 24, keep_box=boxes)["retained_percent"]
        record.update(fixed_status="ok", fixed_percent=round(fixed, 8))
    except rc.Refusal as exc:
        record.update(fixed_status=exc.code)
    args = dict(search_retained=cap, keep_box=boxes)
    try:
        choice = rc.plan(source, face, 24, **args)
    except rc.Refusal as exc:
        record.update(search_status=exc.code)
        return record
    width = choice["width_mm"]
    left = choice["retained_percent"]
    record.update(
        width_mm=width,
        retained_percent=round(left, 8),
        attempts_mm=" ".join(f"{w:g}" for w in choice["width_search"]["attempted_mm"]),
    )
    blank = repeat.blank_for(source, face, width)
    if (
        left > cap * (1 + 1e-12)
        or not math.isclose(left, 100 * blank.Volume / source.Volume, abs_tol=1e-8)
        or repeat.audit(blank, hole, patch)["status"] != "ok"
    ):
        raise ValueError("invalid retained volume or support")
    with TemporaryDirectory() as root:
        directory = Path(root) / "coupons"
        try:
            result = rc.generate(source, face, directory, 24, **args)
        except rc.Refusal as exc:
            if directory.exists():
                raise ValueError("partial export") from exc
            record.update(search_status=exc.code)
            return record
        rc.check_labels(result)
        if (
            result["width_search"] != choice["width_search"]
            or len(result["variants"]) != 3
        ):
            raise ValueError("plan and export disagree")
        import Mesh

        for item in result["variants"]:
            target = directory / item["step"]
            mesh = directory / item["stl"]
            saved = rc.load_step(target)
            rc.resolve_bore(saved, dict(hole, diameter_mm=item["diameter_mm"]))
            if (
                rc.digest(target) != item["step_sha256"]
                or rc.digest(mesh) != item["stl_sha256"]
                or not Mesh.Mesh(str(mesh)).isSolid()
                or not repeat.check_patch(saved, patch)[0]
                or not math.isclose(
                    saved.Volume, item["volume_mm3"], rel_tol=1e-6, abs_tol=1e-6
                )
            ):
                raise ValueError("reopened geometry or hash differs")
            record["reopened"] += 1
    record.update(search_status="ok")
    if fixed is not None:
        record.update(saved_pp=round(fixed - left, 8))
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path)
    p.add_argument("--split", choices=["heldout", "development"])
    p.add_argument("--caps", nargs="+", type=float, default=[5.0])
    args = p.parse_args()
    out = csv.DictWriter(sys.stdout, COLUMNS, lineterminator="\n")
    out.writeheader()
    for cap in args.caps:
        for row in fetch.rows():
            if args.split is None or args.split == row["split"]:
                out.writerow(trial(args.cache, row, cap))
                sys.stdout.flush()


if __name__ == "__main__":
    main()
