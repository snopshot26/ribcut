"""Alternate two RibCut trees on the same STEP files in fresh Linux processes."""

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

from enclosures import fetch

HERE = Path(__file__).resolve().parent
CASES = ("E01", "047", "224", "E06", "E08", "E07")
STAGES = (
    "read",
    "faces",
    "stock",
    "crop",
    "resize",
    "step",
    "tessellate",
    "mesh",
    "stl",
    "reopen",
)


def inputs(cad, boxes):
    with (HERE / "parts.csv").open(encoding="utf-8", newline="") as source:
        screws = {r["file"][:3]: r for r in csv.DictReader(source)}
    boxes_by_id = {r["id"]: r for r in fetch.rows()}
    records = {}
    for key in CASES:
        if key.startswith("E"):
            row = boxes_by_id[key]
            path = fetch.source_path(boxes, row)
            if int(row["solids"]) != 1 or row["split"] != "development":
                raise ValueError(
                    "this run needs a development case with one STEP solid"
                )
            face = int(row["face"])
        else:
            row = screws[key]
            path = cad / row["file"]
            face = {"047": 12, "224": 47}[key]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"{key}: checksum mismatch")
        records[key] = (path, face)
    return records


def timed(counter, label, func):
    def call(*args, **kwargs):
        start = time.perf_counter_ns()
        try:
            return func(*args, **kwargs)
        finally:
            counter[label] += time.perf_counter_ns() - start

    return call


def instrument(rc, mesh, counter):
    """Observe individual calls without reimplementing the export algorithm."""
    for stage, method in (
        ("stock", "enough_wall"),
        ("crop", "crop"),
        ("resize", "resize"),
    ):
        setattr(rc, method, timed(counter, stage, getattr(rc, method)))

    class Proxy:
        def __init__(self, wrapped):
            self.wrapped = wrapped

        def __getattr__(self, name):
            method = getattr(self.wrapped, name)
            key = {
                "exportStep": "step",
                "tessellate": "tessellate",
                "write": "stl",
            }.get(name)
            return timed(counter, key, method) if key else method

    original = rc.export
    constructor = timed(counter, "mesh", mesh.Mesh)

    def export(shape, *args, **kwargs):
        old = mesh.Mesh
        try:
            mesh.Mesh = lambda *a, **kw: Proxy(constructor(*a, **kw))
            return original(Proxy(shape), *args, **kwargs)
        finally:
            mesh.Mesh = old

    rc.export = export


def reopen(rc, mesh, folder, data, hole):
    checks = []
    rc.check_labels(data)
    if len(data["variants"]) != 3:
        raise ValueError("expected three variants")
    for v in data["variants"]:
        step, stl = (folder / v[k] for k in ("step", "stl"))
        shape = rc.load_step(step)
        if not mesh.Mesh(str(stl)).isSolid():
            raise ValueError("open STL")
        if not math.isclose(shape.Volume, v["volume_mm3"], abs_tol=1e-6, rel_tol=1e-6):
            raise ValueError("reopened volume")
        rc.resolve_bore(shape, dict(hole, diameter_mm=v["diameter_mm"]))
        if rc.digest(stl) != v["stl_sha256"] or rc.digest(step) != v["step_sha256"]:
            raise ValueError("changed export")
        checks.append((round(shape.Volume, 6), v["diameter_mm"], v["stl_sha256"]))
    return checks


def once(engine, filename, face, operation, profile):
    sys.path.insert(0, str(engine.resolve()))
    import ribcut as rc

    rc.cad()
    import Mesh

    costs = Counter()
    if profile:
        instrument(rc, Mesh, costs)
    status = "ok"
    written = 0
    checked = []
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        wall = time.perf_counter_ns()
        cpu = time.process_time_ns()
        shape = timed(costs, "read", rc.load_step)(filename)
        holes = timed(costs, "faces", lambda: list(rc.candidates(shape)))()
        (hole,) = (h for h in holes if h["face"] == face)
        begin = time.perf_counter_ns()
        try:
            if operation == "plan":
                data = rc.plan(shape, face, auto_width=True)
            else:
                data = rc.generate(shape, face, out, auto_width=True)
        except ValueError as exc:
            # Two known refusals, including legacy text before typed errors.
            status = getattr(exc, "code", None)
            if not hasattr(rc, "Refusal"):
                status = {
                    "Stepped or counterbored hole": "step",
                    "Unexpected volume change after resizing. Check nearby features and try a wider crop": "volume_mismatch",
                }.get(str(exc))
            if status not in ("step", "volume_mismatch"):
                raise
            if out.exists():
                raise ValueError("partial output") from exc
        method_ns = time.perf_counter_ns() - begin
        if status == "ok":
            if operation == "generate":
                written = sum(p.stat().st_size for p in out.iterdir())
                checked = timed(costs, "reopen", reopen)(rc, Mesh, out, data, hole)
            else:
                checked = [
                    data["width_mm"],
                    round(data["blank_volume_mm3"], 6),
                    data["trial_diameters_mm"],
                ]
        cpu = time.process_time_ns() - cpu
        wall = time.perf_counter_ns() - wall
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(
        status=status,
        fingerprint=hashlib.sha256(json.dumps(checked).encode()).hexdigest(),
        wall_ms=wall / 1e6,
        cpu_ms=cpu / 1e6,
        rss_kib=peak,
        bytes=written,
        operation_ms=method_ns / 1e6,
        **{f"{key}_ms": costs[key] / 1e6 for key in STAGES},
    )


def experiment(args):
    cases = inputs(args.cad, args.boxes)
    engines = [("A", args.reference), ("B", args.candidate)]
    fingerprints = {}
    writer = None
    with args.output.open("x", encoding="utf-8", newline="") as f:
        for pair in range(args.pairs + 1):
            for operation in ("plan", "generate"):
                for key, (path, face) in cases.items():
                    for order, (label, engine) in enumerate(
                        engines if pair % 2 else engines[::-1], 1
                    ):
                        cmd = [
                            sys.executable,
                            "-B",
                            __file__,
                            "--child",
                            str(engine),
                            str(path),
                            str(face),
                            operation,
                        ]
                        if args.profile:
                            cmd.append("--profile")
                        result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
                        values = json.loads(result.stdout.splitlines()[-1])
                        record = dict(
                            pair=pair,
                            order=order,
                            engine=label,
                            operation=operation,
                            case=key,
                            face=face,
                            **values,
                        )
                        if writer is None:
                            writer = csv.DictWriter(
                                f, record.keys(), lineterminator="\n"
                            )
                            writer.writeheader()
                        writer.writerow(record)
                        f.flush()
                        current = (values["status"], values["fingerprint"])
                        accepted = {"ok"}
                        if key == "E07":
                            accepted = {"step"}
                        if key == "E06" and operation == "generate":
                            accepted.add("volume_mismatch")
                        if current[
                            0
                        ] not in accepted or current != fingerprints.setdefault(
                            (key, operation), current
                        ):
                            raise ValueError(
                                f"unexpected outcome for {key} in {operation}"
                            )
            print("finished pair", pair, flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        engine, filename, face, operation = sys.argv[2:6]
        result = once(
            Path(engine), Path(filename), int(face), operation, "--profile" in sys.argv
        )
        print(json.dumps(result))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for name in ("cad", "boxes", "reference", "candidate", "output"):
            parser.add_argument(name, type=Path)
        parser.add_argument(
            "--profile", action="store_true", help="split CAD/export phases"
        )
        parser.add_argument("--pairs", type=int, default=8, choices=range(0, 101))
        experiment(parser.parse_args())
