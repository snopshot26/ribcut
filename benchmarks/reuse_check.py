"""Bind each CAD outcome to the three STL files and STEP data sections."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import re
import sys
from unittest.mock import patch

import corpus


def receipt(files):
    return sha256("".join(files).encode("ascii")).hexdigest()


def comparable(entities):
    # OCCT assigns two copies of a process-local serial on a single PRODUCT.
    # The nominal coupon is exported first on B. Keep every other byte.
    pattern = rb"'Open CASCADE STEP translator 7\.9 ([0-9]+)'"
    identifiers = re.findall(pattern, entities)
    if len(identifiers) != 2 or identifiers[0] != identifiers[1]:
        raise ValueError("unexpected STEP product identifiers")
    return re.sub(pattern, b"'Open CASCADE STEP translator 7.9 N'", entities)


def collect(cache, engine, output, start=0, stop=None):
    sys.path.insert(0, str(engine.resolve()))
    import ribcut as rc

    if Path(rc.__file__).resolve().parent != engine.resolve():
        raise ValueError("wrong engine")
    generate = rc.generate
    checks = {}

    def verified(source, face, folder, **kwargs):
        before = source.exportBrepToString()
        try:
            data = generate(source, face, folder, **kwargs)
        finally:
            if source.exportBrepToString() != before:
                raise RuntimeError("source mutated")
        steps, stable, meshes = [], [], []
        for item in data["variants"]:
            step, mesh = folder / item["step"], folder / item["stl"]
            if (
                rc.digest(step) != item["step_sha256"]
                or rc.digest(mesh) != item["stl_sha256"]
            ):
                raise RuntimeError("staged files differ from manifest")
            rc.resolve_bore(
                rc.load_step(step), dict(data, diameter_mm=item["diameter_mm"])
            )
            # Exclude STEP header timestamps, retain the full entity list.
            _, sep, entities = step.read_bytes().partition(b"\nDATA;")
            if not sep or not entities:
                raise RuntimeError("missing STEP DATA section")
            steps.append(sha256(entities).hexdigest())
            stable.append(sha256(comparable(entities)).hexdigest())
            meshes.append(item["stl_sha256"])
        checks.update(
            step_data=receipt(steps), stable=receipt(stable), stl=receipt(meshes)
        )
        return data

    corpus_paths = list(corpus.inputs(cache, False))
    if stop is None:
        stop = len(corpus_paths)
    if not 0 <= start < stop <= len(corpus_paths):
        raise ValueError("invalid model range")
    with (
        output.open("x", newline="", encoding="utf-8") as out,
        patch.object(rc, "generate", verified),
    ):
        writer = csv.DictWriter(
            out, [*corpus.FIELDS, "step_data", "stable", "stl"], lineterminator="\n"
        )
        writer.writeheader()
        for path in corpus_paths[start:stop]:
            checks.clear()
            row = corpus.trial((path, True))
            if (row["status"] == "ok") != bool(checks):
                raise RuntimeError("missing or unexpected output")
            writer.writerow(dict(row, **checks))
            out.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("cache", "engine", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--start", type=int, default=0, help="zero-based first model")
    parser.add_argument("--stop", type=int, help="exclusive upper bound")
    opts = parser.parse_args()
    collect(**vars(opts))
