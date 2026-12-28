"""Check the packaged macro and plate writer without a FreeCAD installation."""

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    with zipfile.ZipFile(Path(sys.argv[1]) / "RibCut-FreeCAD.zip") as package:
        package.extractall(root)
    macro = root / "RibCut.FCMacro"
    compile(macro.read_bytes(), macro.name, "exec")
    cli = [sys.executable, "ribcut.py"]
    catalog = json.loads(subprocess.check_output([*cli, "inserts"], cwd=root))
    assert catalog["cnc-m3x5.7"]["pilot_mm"] == 4
    subprocess.run([*cli, "plate", "examples/trials", "out"], cwd=root, check=True)
    manifest = json.loads((root / "out/manifest.json").read_bytes())
    assert len(manifest["plate"]["objects"]) == 3
    with zipfile.ZipFile(root / "out/plate.3mf") as plate:
        assert plate.testzip() is None
    result = subprocess.run(
        [*cli, "fit", "examples/trials", "examples/fit-synthetic.csv", "--json"],
        cwd=root,
        stdout=subprocess.PIPE,
    )
    assert result.returncode == 1
    counts = json.loads(result.stdout)["totals"]
    assert counts["comparable"] == 9 and counts["false_accepts"] == 1
