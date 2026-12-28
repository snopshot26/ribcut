"""Audit the same STEP inputs on any checkout with the RibCut Python API."""

import argparse
import csv
from functools import cache
import hashlib
import math
import multiprocessing
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = "https://raw.githubusercontent.com/FreeCAD/FreeCAD-library/398e28462638aa1ce4d234d187b169a271d557bf/"
FIELDS = "file,candidates,face,diameter_mm,status,width_mm,reason".split(",")


def inputs(cache, fetch):
    with (HERE / "parts.csv").open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            path = cache / row["file"]
            if fetch and not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(
                    ROOT + urllib.parse.quote(row["path"]), timeout=90
                ) as src:
                    raw = src.read()
                if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                    raise ValueError(row["file"])
                path.write_bytes(raw)
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                raise ValueError(row["file"])
            yield path


@cache
def historical_errors(auto):
    # Older engines only reported strings. Accept exactly the recorded
    # failures for each verified input, never an arbitrary ValueError.
    table = "adaptive.csv" if auto else "fixed.csv"
    with (HERE / table).open(encoding="utf-8") as source:
        return {
            row["file"]: (row["status"], row["reason"])
            for row in csv.DictReader(source)
            if row["status"] in ("import", "generate")
        }


def trial(job):
    path, auto = job
    import ribcut as rc

    rc.cad()
    row = {"file": path.name, "status": "import"}
    import Mesh

    try:
        try:
            part = rc.load_step(path)
        except RuntimeError as exc:
            # 008.step is a known reader failure in both historical runs.
            if (
                path.name == "008.step"
                and type(exc) is RuntimeError
                and historical_errors(auto).get(path.name) == ("import", str(exc))
            ):
                return dict(row, reason=str(exc))
            raise
        holes = list(rc.candidates(part))
        row["candidates"] = len(holes)
        if not holes:
            return dict(row, status="no wall")
        hole = holes[0]
        row.update(
            status="generate",
            face=hole["face"],
            diameter_mm=round(hole["diameter_mm"], 6),
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "trials"
            opts = {"auto_width": True} if auto else {}
            data = rc.generate(part, hole["face"], out, **opts)
            rc.check_labels(data)
            row.update(width_mm=round(data["width_mm"], 6), status="reopen")
            if len(data["variants"]) != 3:
                raise RuntimeError("Expected three trials")
            for variant in data["variants"]:
                solid = rc.load_step(out / variant["step"])
                if not Mesh.Mesh(str(out / variant["stl"])).isSolid():
                    raise ValueError("Reopened STL is not closed")
                if not any(
                    math.isclose(h["diameter_mm"], variant["diameter_mm"], abs_tol=1e-6)
                    and math.isclose(h["depth_mm"], hole["depth_mm"], abs_tol=1e-6)
                    for h in rc.candidates(solid)
                ):
                    raise ValueError("Cannot recover trial diameter and depth")
                if not math.isclose(
                    solid.Volume, variant["volume_mm3"], rel_tol=1e-6, abs_tol=1e-6
                ):
                    raise RuntimeError(f"Volume changed for {path.name}")
            row.update(
                status="ok", reason=data.get("auto_width", {}).get("reason", "fixed")
            )
    except ValueError as exc:
        if row["status"] == "reopen":
            raise
        if hasattr(rc, "Refusal"):
            if not isinstance(exc, rc.Refusal):
                raise
        elif historical_errors(auto).get(path.name) != (row["status"], str(exc)):
            raise
        row.update(reason=str(exc))
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--auto-width", action="store_true")
    parser.add_argument("--engine", type=Path, default=HERE.parent)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine.resolve()))
    jobs = [(p, args.auto_width) for p in inputs(args.cache, args.fetch)]
    with args.output.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
        writer.writeheader()
        with multiprocessing.get_context("spawn").Pool(args.workers) as pool:
            for result in pool.imap(trial, jobs):
                writer.writerow(result)
                f.flush()
