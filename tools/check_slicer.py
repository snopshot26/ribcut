"""Round-trip the shipped bracket plate through the PrusaSlicer CLI."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    root = Path(__file__).resolve().parents[1]
    slicer = sys.argv[1] if len(sys.argv) > 1 else "prusa-slicer"
    with TemporaryDirectory() as tmp:
        plate = Path(tmp) / "trials"
        subprocess.run(
            [sys.executable, root / "ribcut.py", "plate", root / "examples/trials", plate],
            check=True, stdout=subprocess.DEVNULL,
        )
        for model in [plate / "plate.3mf", root / "docs/bracket.3mf"]:
            info = subprocess.check_output([slicer, "--info", model], text=True)
            if info.count("manifold = yes") != 3:
                raise ValueError(f"Expected three closed objects in {model}: {info}")
            stl = Path(tmp) / (model.stem + ".stl")
            subprocess.run(
                [slicer, "--export-stl", "--dont-arrange", "-o", stl, model], check=True
            )
            summary = subprocess.check_output([slicer, "--info", stl], text=True)
            fields = dict(line.split(" = ", 1) for line in summary.splitlines() if " = " in line)
            for key, expected in dict(number_of_parts=3, number_of_facets=10254,
                                      size_x=82, size_y=24, size_z=15,
                                      min_x=69, min_y=98, min_z=0).items():
                if abs(float(fields[key]) - expected) > 0.001:
                    raise ValueError(f"Unexpected {key} in {model}: {fields[key]}")
            print(model.name, summary)


if __name__ == "__main__":
    main()
