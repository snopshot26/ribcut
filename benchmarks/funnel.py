"""Audit the recorded first-face benchmark against a local STEP cache.

Run python benchmarks/funnel.py CACHE [--joined RESULTS.csv]. No CAD run is
needed. The final column counts reopened exports retaining at most half of
the input volume before resizing, using the recorded four-decimal percentages.
"""

import argparse
import csv
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
GROUPS = {
    "Bearings",
    "Mountings",
    "Nuts",
    "Pulleys",
    "RetainingRings",
    "Standoff",
    "T-nuts",
    "Washers",
}
STAGES = ("inputs", "imported", "first_face", "planned", "exported", "at_most_50_pct")


def read_table(path, required):
    rows = {}
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or set(required.split()) != set(fields):
            raise ValueError(f"{path.name}: invalid header")
        for row in reader:
            if None in row or None in row.values() or not row["file"]:
                raise ValueError(f"{path.name}: malformed row {reader.line_num}")
            name = row["file"]
            if name in rows:
                raise ValueError(f"{path.name}: duplicate {name}")
            rows[name] = row
    return rows


def check_keys(label, keys, expected):
    if keys != expected:
        missing = sorted(expected - keys)
        extra = sorted(keys - expected)
        raise ValueError(f"{label}: missing {missing}, unexpected {extra}")


def outcomes(name, row):
    status = row["status"]
    imported = status != "import"
    exported = status == "ok"
    face = bool(row["face"])
    planned = small = False
    if face:
        if (
            status not in ("ok", "generate", "reopen")
            or min(int(row["face"]), int(row["candidates"])) < 1
        ):
            raise ValueError(f"{name}: inconsistent face or status")
        planned = row["plan"] == "ok"
        if row["plan"] not in ("ok", "reject") or (exported and not planned):
            raise ValueError(f"{name}: inconsistent plan")
        if row["generate"] != ("ok" if exported else "reject"):
            raise ValueError(f"{name}: inconsistent export")
        retained = row["retained_percent"]
        if planned:
            percent = float(retained)
            if not 0 <= percent <= 100:
                raise ValueError(f"{name}: invalid retained percentage")
            small = exported and percent <= 50
        elif retained:
            raise ValueError(f"{name}: rejected plan has a volume")
    elif (status, row["candidates"]) not in (("import", ""), ("no wall", "0")):
        raise ValueError(f"{name}: missing face or inconsistent status")

    return (1, imported, face, planned, exported, small)


def audit(cache, tables=HERE):
    parts = read_table(tables / "parts.csv", "file path sha256")
    adaptive = read_table(
        tables / "adaptive.csv",
        "file candidates face diameter_mm status width_mm reason",
    )
    preview = read_table(
        tables / "preview.csv",
        "file plan generate retained_percent plan_ms generate_ms",
    )
    check_keys("parts.csv", parts.keys(), {p.name for p in cache.glob("*.step")})
    if not parts:
        raise ValueError("Empty corpus")
    for field in ("path", "sha256"):
        if len({p[field] for p in parts.values()}) != len(parts):
            raise ValueError(f"parts.csv: duplicate {field}")
    check_keys("adaptive.csv", adaptive.keys(), parts.keys())
    faces = {name for name, row in adaptive.items() if row["face"]}
    check_keys("preview.csv", preview.keys(), faces)

    empty = dict.fromkeys(
        ["plan", "generate", "retained_percent", "plan_ms", "generate_ms"], ""
    )
    results = []
    counts = defaultdict(Counter)
    for name, part in sorted(parts.items()):
        data = (cache / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != part["sha256"]:
            raise ValueError(f"{name}: SHA-256 mismatch")
        groups = GROUPS.intersection(PurePosixPath(part["path"]).parts[:-1])
        if len(groups) != 1:
            raise ValueError(f"{name}: expected one part group")
        group = groups.pop()
        row = part | adaptive[name] | preview.get(name, empty)
        stages = outcomes(name, row)
        counts[group].update(dict(zip(STAGES, stages, strict=True)))
        results.append(dict(row, group=group, size_bytes=len(data)))
    return counts, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument(
        "--joined", type=Path, help="write one row per input to a new file"
    )
    args = parser.parse_args()
    try:
        counts, rows = audit(args.cache)
        if args.joined:
            with args.joined.open("x", newline="", encoding="utf-8") as output:
                writer = csv.DictWriter(output, rows[0].keys(), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["group", *STAGES])
    total = Counter()
    for group, counts_by_stage in sorted(counts.items()):
        writer.writerow([group, *(counts_by_stage[key] for key in STAGES)])
        total.update(counts_by_stage)
    writer.writerow(["Total", *(total[key] for key in STAGES)])


if __name__ == "__main__":
    main()
