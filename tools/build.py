"""Build the offline example viewer using only the Python standard library."""

import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
TRIALS = EXAMPLES / "trials"


def pack(path, digest=None):
    data = path.read_bytes()
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Stale manifest for {path}")
    return base64.b64encode(zlib.compress(data, 9)).decode("ascii")


def dimensions(path):
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + count * 50:
        raise ValueError(f"Invalid binary STL at {path}")
    points = [
        vertex
        for triangle in range(count)
        for vertex in struct.iter_unpack(
            "<3f", data[96 + triangle * 50 : 132 + triangle * 50]
        )
    ]
    return [max(axis) - min(axis) for axis in zip(*points)]


def build():
    manifest = json.loads((TRIALS / "manifest.json").read_text())
    source = {
        "id": "Source",
        "step": "../bracket.step",
        "stl": "../bracket.stl",
        "step_sha256": manifest["source_sha256"],
        "diameter_mm": manifest["diameter_mm"],
        "volume_mm3": manifest["source_volume_mm3"],
    }
    parts = []
    for entry in [source, *manifest["variants"]]:
        part = {
            "label": "Trial " + entry["id"] if entry is not source else "Source",
            "diameter": round(entry["diameter_mm"], 4),
            "delta": entry.get("delta_mm"),
            "volume": entry["volume_mm3"],
            "size": dimensions(TRIALS / entry["stl"]),
        }
        for ext in ("step", "stl"):
            file = (TRIALS / entry[ext]).resolve()
            part[ext] = {
                "path": file.relative_to(EXAMPLES).as_posix(),
                "data": pack(file, entry.get(ext + "_sha256")),
            }
        parts.append(part)
    # Rebuild from the verified, checked-in meshes. The HTML remains portable
    # even when copied without the rest of docs/.
    model_name = "bracket.3mf"
    with TemporaryDirectory() as tmp:
        plate = Path(tmp) / "sample"
        subprocess.run([sys.executable, str(ROOT / "ribcut.py"), "plate", str(TRIALS),
                        str(plate)], stdout=subprocess.DEVNULL, check=True)
        model = (plate / "plate.3mf").read_bytes()
        # The public download has a different name from the CLI's plate.3mf.
        data = json.loads((plate / "manifest.json").read_bytes())
        data["plate"]["file"] = model_name
        layout = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode("utf-8")
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    html = template.replace("@PARTS@", json.dumps(parts, separators=(",", ":")))
    html = html.replace("@VERSION@", manifest["freecad_version"])
    html = html.replace("@DEPTH@", f"{manifest['depth_mm']:g}")
    output = ROOT / "docs" / "index.html"
    output.parent.mkdir(exist_ok=True)
    html = html.replace("@PLATE@", base64.b64encode(model).decode("ascii"))
    html = html.replace("@LAYOUT@", base64.b64encode(layout).decode("ascii"))
    (output.parent / model_name).write_bytes(model)
    (output.parent / "layout.json").write_bytes(layout)
    output.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    build()
