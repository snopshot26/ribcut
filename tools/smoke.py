"""Exercise the unpacked macro kit and release examples without FreeCAD."""

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def check_digest(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path}")


def plate_contents(model, layout):
    # Check each container against its own digest. ZIP metadata and zlib can
    # vary by host, so compare the uncompressed files and remaining layout.
    data = json.loads(layout.read_bytes())
    if len(data.get("plate", {}).get("objects", [])) != 3:
        raise ValueError(f"Expected three trials in {layout}")
    if data["plate"].pop("file") != model.name:
        raise ValueError(f"Expected {model.name} in {layout}")
    check_digest(model, data["plate"].pop("sha256"))
    with zipfile.ZipFile(model) as plate:
        names = ["3D/3dmodel.model", "[Content_Types].xml", "_rels/.rels"]
        if sorted(plate.namelist()) != names:
            raise ValueError(f"Unexpected 3MF members in {model}")
        return data, [plate.read(name) for name in names]


def smoke(packages, root):
    with zipfile.ZipFile(packages / "RibCut-FreeCAD.zip") as package:
        package.extractall(root)
    for name in ("RibCut.FCMacro", "ribcut.py", "fit.py", "gauge.py", "USAGE.md", "FIELD-TEST.md"):
        if not (root / name).read_bytes().strip():
            raise ValueError(f"Empty {name}")
    macro = root / "RibCut.FCMacro"
    compile(macro.read_bytes(), macro.name, "exec")

    trials = root / "examples/trials"
    manifest = json.loads((trials / "manifest.json").read_bytes())
    check_digest(root / "examples/bracket.step", manifest["source_sha256"])
    for part in [*manifest["variants"], manifest["full_part"]]:
        for ext in ("step", "stl"):
            check_digest(trials / part[ext], part[ext + "_sha256"])

    def run(*args, code=0):
        # Keep sibling imports, but ignore PYTHONPATH and installed packages.
        result = subprocess.run([sys.executable, "-ES", *args], cwd=root, capture_output=True)
        if result.returncode != code:
            raise ValueError(f"{args} returned {result.returncode}, expected {code}: {result.stderr!r}")
        return result

    catalog = json.loads(run("ribcut.py", "inserts").stdout)
    if catalog["cnc-m3x5.7"]["pilot_mm"] != 4:
        raise ValueError("Unexpected M3 pilot diameter")
    # Building the CLI's choices also reads the packaged case table, offline.
    if b"E01" not in run("benchmarks/enclosures/fetch.py", "--help").stdout:
        raise ValueError("Missing keypad tray in the packaged source list")
    run("ribcut.py", "plate", "examples/trials", "out")
    built = plate_contents(root / "out/plate.3mf", root / "out/manifest.json")
    if built != plate_contents(packages / "bracket.3mf", packages / "layout.json"):
        raise ValueError("Release plate or layout differs from the packaged example")
    refusal = run("ribcut.py", "plate", "examples/trials", "small", "--bed", "10", "10", code=1)
    if b"exceeds the bed width" not in refusal.stderr or (root / "small").exists():
        raise ValueError("Expected a bed width refusal without output")

    fit = run("ribcut.py", "fit", "examples/trials", "examples/fit-synthetic.csv", "--json", code=1)
    counts = json.loads(fit.stdout)["totals"]
    if counts["comparable"] != 9 or counts["false_accepts"] != 1:
        raise ValueError("Unexpected synthetic fit result")
    blank = run("gauge.py", "examples/trials", "series-plan.csv", "fit-log.csv",
                "gauge-log.csv", "--json", code=3)
    report = json.loads(blank.stdout)
    if report["status"] != "inconclusive" or report["rows"]:
        raise ValueError("Expected inconclusive blank gauge forms")
    sample = run("gauge.py", "examples/trials", "examples/series-synthetic.csv",
                 "examples/fit-gap-synthetic.csv", "examples/gauge-synthetic.csv", "--json", code=1)
    report = json.loads(sample.stdout)
    totals = report["totals"]
    if (report["status"] != "false_accept" or totals["expected"] != 9 or totals["complete"] != 6
            or totals["coupon_vs_part"]["false_accepts"] != 1 or totals["gauge_vs_part"]["false_accepts"]
            or totals["missing_gauges"] != 1 or totals["disagreements"] != 1
            or totals["matches_on_complete"] != {"coupon": 5, "gauge": 6}):
        raise ValueError("Unexpected synthetic gauge result")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(sys.argv[1]), Path(tmp))
