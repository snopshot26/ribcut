"""Audit each protected enclosure coupon, source replay and 3MF separately."""

import argparse
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import fetch
import repeat

sys.path.insert(0, str(fetch.HERE.parent))
import resize  # noqa: E402
import ribcut as rc  # noqa: E402
from test_plate import Plate  # noqa: E402

FIELDS = "case face source plan width_mm export trial diameter_mm coupon rim_points apply full full_rim_points crop_back plate".split()


def reason(case, step, exc):
    print(case, step, str(exc), file=sys.stderr, flush=True)
    return getattr(exc, "code", None) or type(exc).__name__


def verify_shape(root, item, initial, prepared, radius, part, box):
    result, points = resize.reopen(root, item, initial, prepared, radius, part)
    if not repeat.check_patch(result, box)[0]:
        raise ValueError("support loss on reopening")
    return result, points


def audit(row, cache, root):
    case = row["id"]
    face = int(row["face"])
    base = dict(case=case, face=face)
    path = fetch.source_path(cache, row)
    part = fetch.load(cache, row)
    patch = fetch.box(row)
    boxes = [fetch.vector(row["box_min_mm"]) + fetch.vector(row["box_max_mm"])]
    opts = dict(keep_box=boxes, search_retained=5)
    original = part.exportBrepToString()
    if int(row["solids"]) == 1:
        digest = rc.digest(path)
        base["source"] = "original"
    else:
        # An assembly digest never identifies one of its extracted components.
        try:
            raw, solid, index = rc.snapshot_selection(part.copy(), face)
        except ValueError as exc:
            if str(exc) != "Source STEP geometry does not match the selected solid":
                raise
            base["source"] = "snapshot_refused"
            path = digest = None
        else:
            path = root / "source.step"
            path.write_bytes(raw)
            digest = rc.digest(path)
            part, face = solid, index
            original = part.exportBrepToString()
            base.update(source="snapshot", face=face)
    try:
        plan = rc.plan(part, face, **opts)
    except rc.Refusal as exc:
        base["plan"] = reason(case, "plan", exc)
        yield base
        return
    width = plan["width_mm"]
    base.update(plan="ok", width_mm=width)
    prepared = rc.prepare(
        part.copy(), face, 24, [-0.1, 0.0, 0.1], boxes=boxes, search_retained=5
    )
    geometry, radii, _, blank, _, choice = prepared
    folder = root / "trials"
    try:
        manifest = rc.generate(part, face, folder, source_hash=digest, **opts)
    except rc.Refusal as exc:
        if part.exportBrepToString() != original:
            raise ValueError("input changed during refused export") from exc
        if folder.exists():
            raise ValueError("partial export") from exc
        base["export"] = reason(case, "export", exc)
        yield base
        return
    base["export"] = "ok"
    rc.check_labels(manifest)
    if part.exportBrepToString() != original:
        raise ValueError("input changed")
    if (
        plan["width_search"] != manifest["width_search"]
        or manifest["width_search"] != choice
        or plan["face"] != manifest["face"]
        or plan["face"] != face
        or not rc.matches(plan["blank_volume_mm3"], blank.Volume)
        or manifest["width_mm"] != width
        or manifest.get("source_sha256") != digest
    ):
        raise ValueError("preview and generation differ")
    packaged = root / "plate"
    plate = rc.plate(folder, packaged)
    if plate["trials_manifest_sha256"] != rc.digest(folder / "manifest.json"):
        raise ValueError("plate refers to a different manifest")
    Plate().check_package(folder, packaged)
    base["plate"] = "ok"
    for number, (item, radius, target) in enumerate(
        zip(manifest["variants"], radii, plan["trial_diameters_mm"], strict=True), 1
    ):
        result = dict(base, trial=number, diameter_mm=round(target, 7))
        if not rc.matches(2 * radius, target) or not rc.matches(
            item["diameter_mm"], target
        ):
            raise ValueError("diameter changed")
        coupon = None
        try:
            coupon, count = verify_shape(
                folder, item, blank.copy(), prepared, radius, "coupon", patch
            )
            result.update(coupon="ok", rim_points=count)
        except ValueError as exc:
            result["coupon"] = reason(case, "coupon", exc)
        if path is None:
            result["apply"] = "no_snapshot"
            yield result
            continue
        out = root / f"full-{number}"
        try:
            full_run = rc.apply(path, folder, out, number)
        except rc.Refusal as exc:
            if out.exists():
                raise ValueError("partial full export") from exc
            result["apply"] = reason(case, "apply", exc)
            yield result
            continue
        if (
            full_run["source_sha256"] != digest
            or full_run["trials_manifest_sha256"] != rc.digest(folder / "manifest.json")
            or full_run["selected_trial"]["id"] != item["id"]
            or full_run["selected_trial"]["stl_sha256"] != item["stl_sha256"]
        ):
            raise ValueError("wrong source or trial")
        result["apply"] = "ok"
        try:
            full, count = verify_shape(
                out,
                dict(full_run["full_part"], diameter_mm=target),
                part.copy(),
                prepared,
                radius,
                "full",
                patch,
            )
            result.update(full="ok", full_rim_points=count)
            if coupon is not None:
                result["crop_back"] = (
                    "ok"
                    if rc.same_solid(
                        rc.crop(full, *geometry[:2], width), coupon, geometry[:2]
                    )
                    else "mismatch"
                )
        except ValueError as exc:
            result["full"] = reason(case, "full", exc)
        yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--case", choices=[r["id"] for r in fetch.rows()])
    args = parser.parse_args()
    writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
    writer.writeheader()
    failures = []
    for row in fetch.rows():
        if args.case and row["id"] != args.case:
            continue
        with TemporaryDirectory() as tmp:
            for record in audit(row, args.cache, Path(tmp)):
                writer.writerow(record)
                sys.stdout.flush()
                # A structured refusal is evidence. A failed post-export
                # check must fail the audit, even when later trials succeed.
                if record.get("export") == "ok" and (
                    record.get("coupon") != "ok"
                    or record.get("plate") != "ok"
                    or not record.get("apply")
                    or (
                        record["apply"] == "ok"
                        and (
                            record.get("full") != "ok"
                            or record.get("crop_back") != "ok"
                        )
                    )
                ):
                    failures.append(f"{row['id']}/{record['trial']}")
    if failures:
        raise SystemExit("Unverified export(s): " + ", ".join(failures))


if __name__ == "__main__":
    main()
