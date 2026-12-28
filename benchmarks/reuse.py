"""Check paired runs and the full STEP replay before summarizing mesh reuse."""

import argparse
import csv
from itertools import product
import math
from pathlib import Path
import re
from statistics import median

from corpus import FIELDS

HERE = Path(__file__).resolve().parent
FACES = {"E01": 29, "047": 12, "224": 47, "E06": 314, "E08": 102, "E07": 96}


def rows(path):
    with path.open(encoding="utf-8", newline="") as table:
        return list(csv.DictReader(table))


def digest(value):
    return re.fullmatch("[a-f0-9]{64}", value) is not None


def geometry(a, b):
    previous = rows(HERE / "adaptive.csv")
    reference = rows(HERE / "resize.csv")
    if len(previous) != 228 or len(reference) != 228:
        raise ValueError("expected the complete historical corpus")
    retained = successes = changes = 0
    for old, ref, x, y in zip(previous, reference, rows(a), rows(b), strict=True):
        name = ref["file"]
        ok = ref["status"] == "ok"
        if name != old["file"] or (old["status"] == "ok" and not ok):
            raise ValueError(f"{name}: missing historical success or changed order")
        for item in (x, y):
            if {k: item[k] for k in FIELDS} != ref:
                raise ValueError(f"{name}: different selection or outcome")
            for key in ("step_data", "stable", "stl"):
                if not (digest(item[key]) if ok else item[key] == ""):
                    raise ValueError(f"{name}: unexpected {key} receipt")
        if x["stable"] != y["stable"] or x["stl"] != y["stl"]:
            raise ValueError(f"{name}: changed STEP entities or STL")
        retained += old["status"] == "ok"
        successes += ok
        changes += x["step_data"] != y["step_data"]
    if retained != 143 or successes != 150:
        raise ValueError("different historical totals")
    print(f"228 matched outcomes, {retained} retained, {successes} matched triples, "
          f"{changes} raw STEP receipts differ")


def checked(path):
    slots = product(range(9), ("plan", "generate"), FACES, (1, 2))
    fingerprints = {}
    result = []
    for row, (pair, op, case, order) in zip(rows(path), slots, strict=True):
        engine = ("AB" if pair % 2 else "BA")[order - 1]
        expected = "step" if case == "E07" else "ok"
        if case == "E06" and op == "generate":
            expected = "volume_mismatch"
        if (int(row["pair"]), row["operation"], row["case"], int(row["order"]),
                row["engine"], int(row["face"]), row["status"]) != (
                pair, op, case, order, engine, FACES[case], expected):
            raise ValueError(f"wrong slot or outcome: {pair}, {op}, {case}, {engine}")
        stamp = row["fingerprint"]
        if not digest(stamp) or fingerprints.setdefault((op, case), stamp) != stamp:
            raise ValueError(f"changed work for {op} {case}")
        writes = op == "generate" and expected == "ok"
        times = {key: float(val) for key, val in row.items() if key.endswith("_ms")}
        for key in ("wall_ms", "cpu_ms", "operation_ms", "read_ms", "faces_ms"):
            if not math.isfinite(times[key]) or times[key] <= 0:
                raise ValueError(f"invalid {key}")
        reopen = times["reopen_ms"]
        if not math.isfinite(reopen) or reopen < 0 or (reopen > 0) != writes:
            raise ValueError("unexpected or missing reopen check")
        stages = ("stock", "crop", "resize", "step", "tessellate", "mesh", "stl")
        if any(times[f"{key}_ms"] != 0 for key in stages):
            raise ValueError("expected a run without --profile")
        elapsed = times["read_ms"] + times["faces_ms"] + times["operation_ms"] + reopen
        if times["wall_ms"] + 1e-6 < elapsed or int(row["rss_kib"]) <= 0:
            raise ValueError("inconsistent wall time or peak memory")
        size = int(row["bytes"])
        if size < 0 or (size > 0) != writes:
            raise ValueError(f"incorrect output size for {op} {case}")
        if pair:
            result.append(row)
    return result


def summarize(records, label, metric="wall_ms"):
    aggregate = max if metric == "rss_kib" else sum
    a, b = [
        [aggregate(float(r[metric]) for r in records
                   if r["engine"] == side and int(r["pair"]) == i) for i in range(1, 9)]
        for side in "AB"
    ]
    pct = [100 * (x - y) / x for x, y in zip(a, b, strict=True)]
    print(f"{label:18} {metric:12} {median(a):12.2f} {median(b):12.2f} "
          f"{median(pct):7.2f}% [{min(pct):7.2f}, {max(pct):7.2f}]")
    return pct


def report(records):
    print("case or group      metric           A median     B median   paired    [min, max] %")
    for op in ("generate", "plan"):
        group = [r for r in records if r["operation"] == op]
        ok = [r for r in group if r["status"] == "ok"]
        effect = summarize(ok, op + " ok")
        if op == "generate":
            print("Paired reductions:", ", ".join(f"{p:.3f}%" for p in effect))
            print("Improved sums:", sum(p > 0 for p in effect), "/ 8")
            # Post hoc sensitivity only. Keep all eight matched repeats.
            for omitted in sorted({r["case"] for r in ok}):
                rest = [r for r in ok if r["case"] != omitted]
                reductions = summarize(rest, "excluding " + omitted)
                print("Improved sums:", sum(p > 0 for p in reductions), "/ 8")
            summarize(ok, op + " ok", "bytes")
        for metric in ("cpu_ms", "operation_ms", "rss_kib"):
            summarize(ok, op + " ok", metric)
        summarize(group, op + " all")
        for case in FACES:
            summarize([r for r in group if r["case"] == case], op + " " + case)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "candidate", "pairs"):
        parser.add_argument(f"--{name}", default=HERE / f"reuse-{name}.csv", type=Path)
    args = parser.parse_args()
    geometry(args.base, args.candidate)
    report(checked(args.pairs))
