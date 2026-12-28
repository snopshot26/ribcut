"""Compare a plan and full generation on every candidate in the adaptive run."""

import argparse
import csv
import math
from pathlib import Path
import sys
import tempfile
import time

from corpus import HERE, inputs


def measure(rc, path, row, preview):
    start = time.perf_counter_ns()
    try:
        shape = rc.load_step(path)
        face = int(row["face"])
        if preview:
            report = rc.plan(shape, face, auto_width=True)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                report = rc.generate(shape, face, Path(tmp) / "trials", auto_width=True)
                end = time.perf_counter_ns()
                return report, (end - start) / 1e6
    except rc.Refusal:
        report = None
    return report, (time.perf_counter_ns() - start) / 1e6


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verified = {p.name: p for p in inputs(args.cache, False)}
    sys.path.insert(0, str(HERE.parent))
    import ribcut as rc

    rc.cad()
    with (HERE / "adaptive.csv").open() as f:
        jobs = [r for r in csv.DictReader(f) if r["face"]]
    with args.output.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            ["file", "plan", "generate", "retained_percent", "plan_ms", "generate_ms"]
        )
        for i, row in enumerate(jobs):
            path = verified[row["file"]]
            order = [True, False] if i % 2 else [False, True]
            results = {flag: measure(rc, path, row, flag) for flag in order}
            plan, preview_ms = results[True]
            manifest, export_ms = results[False]
            if bool(manifest) != (row["status"] == "ok"):
                raise ValueError(f"Unexpected generation result for {path.name}")
            if manifest and (
                not plan
                or plan["auto_width"] != manifest["auto_width"]
                or not all(
                    math.isclose(d, v["diameter_mm"], abs_tol=1e-8)
                    for d, v in zip(
                        plan["trial_diameters_mm"], manifest["variants"], strict=True
                    )
                )
            ):
                raise ValueError(f"Plan differs from export at {path.name}")
            writer.writerow(
                [
                    path.name,
                    "ok" if plan else "reject",
                    "ok" if manifest else "reject",
                    round(plan["retained_percent"], 4) if plan else "",
                    preview_ms,
                    export_ms,
                ]
            )
            f.flush()


if __name__ == "__main__":
    main()
