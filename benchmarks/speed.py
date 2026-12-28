"""Time three standard coupons at a fixed width on every tenth baseline success."""

import argparse
import csv
import importlib.util
import math
import sys
import tempfile
import time
from pathlib import Path

from corpus import HERE, inputs


def engine(folder, name):
    spec = importlib.util.spec_from_file_location(name, folder / "ribcut.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    module.cad()
    return module


def measure(rc, path):
    with tempfile.TemporaryDirectory() as d:
        start = time.perf_counter_ns()
        part = rc.load_step(path)
        face = list(rc.candidates(part))[0]["face"]
        report = rc.generate(part, face, Path(d) / "trials")
        elapsed = time.perf_counter_ns() - start
    return elapsed / 1e6, report["variants"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verified = {p.name: p for p in inputs(args.cache, False)}
    with (HERE / "fixed.csv").open() as f:
        paths = [verified[r["file"]] for r in csv.DictReader(f) if r["status"] == "ok"][
            ::10
        ]
    engines = [
        ("v0.7.0", engine(args.baseline, "previous")),
        ("current", engine(HERE.parent, "current")),
    ]
    with args.output.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["pair", "file", "engine", "wall_ms", "matching_stls"])
        for pair in range(7):
            for path in paths:
                observations = [
                    (name, *measure(rc, path))
                    for name, rc in (engines[::-1] if pair % 2 else engines)
                ]
                matches = 0
                for a, b in zip(observations[0][2], observations[1][2], strict=True):
                    if not math.isclose(
                        a["volume_mm3"], b["volume_mm3"], rel_tol=1e-6, abs_tol=1e-6
                    ):
                        raise ValueError(f"Volume mismatch at {path.name}")
                    matches += a["stl_sha256"] == b["stl_sha256"]
                if pair:  # exclude the first, warm-up pair
                    for name, ms, _ in observations:
                        writer.writerow([pair, path.name, name, ms, matches])
                    f.flush()


if __name__ == "__main__":
    main()
