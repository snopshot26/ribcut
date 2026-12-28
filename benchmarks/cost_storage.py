"""Check the logical bytes staged for one export, outside the timing run."""

import argparse
from contextlib import contextmanager
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cost


def staged(root):
    return sum(p.stat().st_size for p in Path(root).iterdir() if p.is_file())


def check(rc, source, face):
    checkpoints = []
    rename = Path.rename

    def checkpoint(path, destination):
        checkpoints.append(staged(path))
        return rename(path, destination)

    @contextmanager
    def scratch(*args, **kwargs):
        with TemporaryDirectory(*args, **kwargs) as path:
            try:
                yield path
            finally:
                if Path(path).exists():
                    checkpoints.append(staged(path))

    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        shape = rc.load_step(source)
        with (
            patch.object(rc, "TemporaryDirectory", scratch),
            patch.object(Path, "rename", checkpoint),
        ):
            try:
                data = rc.generate(shape, face, out, auto_width=True)
            except ValueError as exc:
                if not str(exc).startswith(
                    (
                        "Unexpected volume change after resizing",
                        "Stepped or counterbored hole",
                        "[step]",
                        "[volume_mismatch]",
                    )
                ) or list(Path(tmp).iterdir()):
                    raise
                return "refused", max(checkpoints, default=0), 0
        rc.check_labels(data)
        size = staged(out)
        if checkpoints != [size] or list(Path(tmp).iterdir()) != [out]:
            raise ValueError("unexpected staging directory or payload")
        return "ok", checkpoints[0], size


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cad", "boxes", "engine"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine.resolve()))
    import ribcut as rc

    rc.cad()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "status", "staged_bytes", "output_bytes"])
    for key, (path, face) in cost.inputs(args.cad, args.boxes).items():
        writer.writerow([key, *check(rc, path, face)])
        sys.stdout.flush()
