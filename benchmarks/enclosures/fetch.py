"""Download pinned STEP sources on request and verify the enclosure selections."""

import argparse
import csv
import hashlib
import math
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def rows():
    with (HERE / "cases.csv").open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source, strict=True))


def source_path(cache, row, fetch=False):
    key = row["sha256"]
    size = int(row["bytes"])
    if not re.fullmatch("[0-9a-f]{64}", key) or not 0 < size <= 15_000_000:
        raise ValueError(f"{row['id']}: invalid source record")
    path = Path(cache) / f"{key}.step"
    download = fetch and not path.exists()
    if download:
        url = (
            f"https://raw.githubusercontent.com/{row['repo']}/{row['revision']}/"
            + urllib.parse.quote(row["path"])
        )
        with urllib.request.urlopen(url, timeout=90) as response:
            data = response.read(size + 1)
    else:
        with path.open("rb") as source:
            data = source.read(size + 1)
    if len(data) != size or hashlib.sha256(data).hexdigest() != key:
        raise ValueError(f"{row['id']}: size or SHA-256 mismatch")
    if download:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
    return path


def vector(text):
    values = list(map(float, text.split()))
    if len(values) != 3 or not all(map(math.isfinite, values)):
        raise ValueError("Expected three finite coordinates")
    return values


def box(row):
    """Return the complete required patch in the source STEP coordinate frame."""
    import ribcut as rc

    low, high = vector(row["box_min_mm"]), vector(row["box_max_mm"])
    sides = [b - a for a, b in zip(low, high)]
    if min(sides) <= 0:
        raise ValueError(f"{row['id']}: invalid support bounds")
    return rc.Part.makeBox(*sides, rc.App.Vector(*low))


def load(cache, row):
    """Import the pinned solid. Stop on topology, bore or support mismatch."""
    import ribcut as rc

    rc.cad()
    path = source_path(cache, row)
    solids = rc.Part.read(str(path.resolve())).Solids
    index = int(row["solid"])
    if not 1 <= index <= len(solids) == int(row["solids"]):
        raise ValueError(f"{row['id']}: unexpected STEP solids")
    part = rc.valid(solids[index - 1])
    if len(part.Faces) != int(row["faces"]) or not math.isclose(
        part.Volume, float(row["volume_mm3"]), abs_tol=1e-6, rel_tol=1e-9
    ):
        raise ValueError(f"{row['id']}: solid changed")
    hole = rc.resolve_bore(
        part,
        dict(
            diameter_mm=float(row["diameter_mm"]),
            depth_mm=float(row["depth_mm"]),
            start_mm=vector(row["start_mm"]),
            axis=vector(row["axis"]),
        ),
    )
    if hole["face"] != int(row["face"]):
        raise ValueError(f"{row['id']}: face order changed")
    patch = box(row)
    if not math.isclose(
        part.common(patch).Volume, patch.Volume, abs_tol=1e-6, rel_tol=0
    ):
        raise ValueError(f"{row['id']}: support patch missing")
    return part


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing inputs")
    parser.add_argument(
        "--cad", action="store_true", help="verify solid, face and support patch"
    )
    cases = rows()
    parser.add_argument("--case", choices=[r["id"] for r in cases])
    args = parser.parse_args()
    if args.cad:
        sys.path.insert(0, str(HERE.parents[1]))
    for row in cases:
        if args.case and args.case != row["id"]:
            continue
        path = source_path(args.cache, row, args.fetch)
        if args.cad:
            load(args.cache, row)
        print(row["id"], row["name"], path, f"Solid{row['solid']} Face{row['face']}")


if __name__ == "__main__":
    main()
