# RibCut usage

Compare insert fit in a cutout of the actual part. The included example is a 64 × 44 × 3 mm plate with a rear lip, four mounting holes and a Ø9 mm boss supported on one side. Its blind Ø4.2 mm bore is 13 mm deep. The default crop keeps 24 × 24 mm of the plate, the boss and the portion of the rib inside that square.

## FreeCAD desktop

1. Put `RibCut.FCMacro` and `ribcut.py` together in your FreeCAD macro directory. Open a single STEP solid such as `examples/bracket.step` as a standalone object at the document root.
2. Select the **inside curved wall** of the center hole. Choose Macro → Macros, select RibCut and execute it.
3. Check the nominal diameter in the dialog title, enter the square width in mm, choose diameter or radius and enter signed changes separated by commas.
4. Choose **Coupons only** for your first run. Choose a parent directory. The macro creates a new RibCut folder there, adding a number if necessary. It works on a copy of the selected shape.
5. After a physical trial, repeat with identical settings and choose the matching trial number to also export the complete adjusted part.

## Command line

Use a Python interpreter matching your FreeCAD build with FreeCAD, Part and Mesh available. For a Linux package, adjust PYTHONPATH to the folder containing FreeCAD.so. No GUI is needed.

```sh
export PYTHONPATH=/usr/lib/freecad-python3/lib
/usr/bin/python3 -c 'import FreeCAD, Part, Mesh; print(FreeCAD.Version())'
/usr/bin/python3 ribcut.py sample demo
/usr/bin/python3 ribcut.py inspect demo/bracket.step
```

Inspect lists cylindrical walls with one-based face numbers, axis, starting point, diameter and axial depth. Choose the Ø4.2 mm wall on the Z axis. On the included STEP with FreeCAD 1.1.3 this is face 15. Check the number again after any model change or STEP reimport. Candidates undergo additional geometry checks during generation.

```sh
/usr/bin/python3 ribcut.py generate demo/bracket.step demo/trials --face 15 --width 24 --deltas=-0.1,0,0.1
/usr/bin/python3 ribcut.py generate demo/bracket.step demo/selected --face 15 --width 24 --mode radius --deltas=-0.05,0,0.05 --apply 3
/usr/bin/python3 -m unittest -v
```

Both commands make the same three diameters. Trial 01 is Ø4.1 mm, 02 is Ø4.2 mm and 03 is Ø4.3 mm. The second command also creates `full-03.step` and `full-03.stl` as an example selection. No physical fit result is implied. Use a fresh output directory for each run. The tests skip CAD cases when FreeCAD is missing.

## Reading and printing a run

- STEP and STL pairs use numbered filenames in input order. Keep trials separate and mark each after printing. There are no embossed labels. Files share the source coordinates, so arrange them by translation in your slicer and disable automatic rotation. STL coordinates are in mm.
- Match the planned build orientation, material, walls, infill and slicer settings. Check the sliced base and overhangs. A coupon changes heat flow and structural support at its cut boundaries. Verify the chosen fit on a full part.
- `manifest.json` records face number, geometry, FreeCAD version, inputs, volumes in mm³ and SHA-256 digests for exported files. Each trial's `delta_mm` is a **diameter** change. The CLI includes a source STEP digest. The macro uses an in-memory shape and leaves this field null. STEP timestamps and hashes can vary between runs.

## Geometry limits

The crop is a full-length square prism centered on and parallel to the bore axis. It preserves the original coordinate frame. Enlarge the width to include more reinforcement or reduce it to exclude other features. A disconnected crop fails.

Use one valid solid and a straight, complete, unsplit cylindrical hole with planar ends, either through or blind. Resizing removes stock or fills and redrills only the selected axial span. The engine checks for a complete ring with 0.4 mm radial stock beyond the larger of the nominal and requested radii. This geometry check cannot establish minimum printable wall thickness. It probes 0.1 mm past each end and checks volume changes. Avoid stepped, intersecting, tapered, countersunk and threaded holes. The checks cannot recognize every unsupported feature. Inspect exported STEP before fabrication. Assembly structure, feature history and material metadata are outside the export scope.

Use a spacing of at least 0.01 mm between trial diameters and from the nominal bore for nonzero changes. RibCut refuses STL exports if the floating-point coordinate spacing exceeds 0.005 mm. Translate distant source geometry closer to the origin in CAD before extracting the samples.
