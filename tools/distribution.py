"""Rebuild release assets from a clean checkout in a new directory."""

import argparse
import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path


def archive(dest, entries):
    # Fixed timestamps, permissions and uncompressed bytes avoid host zlib differences.
    with zipfile.ZipFile(dest, "x") as output:
        for name, value in sorted(entries.items()):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            output.writestr(
                entry, value.read_bytes() if isinstance(value, Path) else value
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--verify", type=Path, help="directory of downloaded assets")
    args = parser.parse_args()
    dest = args.output.resolve()
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        build(dest, Path(tmp))
    files = sorted(dest.iterdir())
    if not files:
        raise ValueError("empty distribution")
    sums = dest / "SHA256SUMS.txt"
    with sums.open("w", encoding="ascii", newline="\n") as stream:
        for path in files:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            print(digest, path.name, sep="  ")
            print(digest, path.name, sep="  ", file=stream)
    if args.verify:
        if {p.name for p in args.verify.iterdir()} != {p.name for p in [*files, sums]}:
            raise ValueError("different set of release assets")
        for path in [*files, sums]:
            if (args.verify / path.name).read_bytes() != path.read_bytes():
                raise ValueError(f"release mismatch for {path.name}")
            print(f"Identical: {path.name}")


def build(dest, tmp):
    paths = [
        Path(p)
        for p in (
            "RibCut.FCMacro",
            "ribcut.py",
            "fit.py",
            "gauge.py",
            "gauge-log.csv",
            "series-plan.csv",
            "examples/series-synthetic.csv",
            "examples/fit-gap-synthetic.csv",
            "examples/gauge-synthetic.csv",
            "examples/fit-synthetic.csv",
            "USAGE.md",
            "FIELD-TEST.md",
            "fit-log.csv",
            "examples/bracket.step",
            "benchmarks/enclosures/fetch.py",
            "benchmarks/enclosures/cases.csv",
        )
    ]
    paths += [
        p
        for p in Path("examples/trials").iterdir()
        if p.suffix in (".step", ".stl", ".json")
    ]
    archive(dest / "RibCut-FreeCAD.zip", {p.as_posix(): p for p in paths})
    for name in ("bracket.3mf", "layout.json"):
        shutil.copyfile(Path("docs") / name, dest / name)


if __name__ == "__main__":
    main()
