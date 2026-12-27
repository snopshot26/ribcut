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

Use one valid solid and a straight, complete, unsplit cylindrical hole. Through holes need planar openings. Blind holes need a planar opening and either a flat bottom or a complete conical drill point. Resizing removes stock or fills and redrills the selected bore, including any supported point. The engine checks for a complete ring with 0.4 mm radial stock beyond the larger of the nominal and requested radii. This geometry check cannot establish minimum printable wall thickness. It probes 0.1 mm past each end and checks volume changes. Avoid stepped, intersecting, tapered, countersunk and threaded holes. The checks cannot recognize every unsupported feature. Inspect exported STEP before fabrication. Assembly structure, feature history and material metadata are outside the export scope.

### Blind holes with drill points

Select the cylindrical wall. RibCut accepts a single untrimmed cone sharing the full circular rim and ending on the bore axis, with a 90° to 150° included angle. It checks that the point is empty and the surrounding cylinder of stock extends at least 0.1 mm past the deepest original or requested apex. A truncated cone, a countersink or a nearby cavity inside this stock envelope will fail the check.

The cylindrical depth and included angle stay fixed. **Widening the hole moves the tip deeper.** For a Ø3 mm hole with a 7 mm straight wall and a 90° point, the original total depth is 8.5 mm. A Ø3.1 mm trial reaches 8.55 mm. Check clearance below the point before using the full part.

In `inspect` and the manifest, `depth_mm` is the straight wall length. For pointed holes the manifest also gives the original point depth, included angle and direction toward the apex in `drill_point`. Add each trial’s `point_depth_mm` to the straight wall length to get its total depth.

### Precision

Use a spacing of at least 0.01 mm between trial diameters and from the nominal bore for nonzero changes. RibCut refuses STL exports if the floating-point coordinate spacing exceeds 0.005 mm. Translate distant source geometry closer to the origin in CAD before extracting the samples.
