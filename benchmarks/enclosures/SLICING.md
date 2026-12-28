# What would the slicer use for one trial, a plate or the full part?

[File-by-file estimates](slicing.csv) · [Profile](estimate.ini) · [Reproduction script](slice.py) · [CAD checks](ROUNDTRIP.md)

**These are PrusaSlicer predictions.** We did not print the models, weigh
filament, measure build times or test fit. A plate estimate comes from slicing
the actual three-object 3MF. Adding three single-object jobs would miss the
different travel and layer timing.

## Compare the nominal trials

Each entry gives **filament length in mm** and **estimated time in h:mm:ss**.
The single coupon and full part have the diameter shown. Each plate also
includes the two neighboring diameters.

| Part | Single coupon | Plate of three | Full part |
| --- | ---: | ---: | ---: |
| E01 tray, 4.2 mm | 449.21 · 0:08:35 | 1,347.76 · 0:26:16 | 9,143.17 · 2:59:17 |
| E02 top, 3.2 mm | 424.78 · 0:08:17 | 1,274.32 · 0:24:57 | 7,757.60 · 2:24:46 |

On E02, the blank [retained 4.83%](strict-search.csv) of the solid volume.
PrusaSlicer predicted **5.48% of the full part’s filament** for the nominal coupon.
The 5% volume ceiling applies to the CAD blank. It cannot guarantee a
5% ceiling on filament or print time. These two comparisons come from
one design family.

## Coverage

The [original sample](cases.csv) contains 20 selected faces in 15 real STEP
files. Keep all 20 when interpreting the [CAD results](roundtrip.csv).

| Selections | What reached the slicer |
| --- | --- |
| E01, E02 | Three coupon STLs, their 3MF plate and three matching full STLs each |
| E03, E08, E11 | The coupons and plate only. Full replay failed geometry checks |
| E14, E15, E19 | The coupons and plate only. No verified standalone source snapshot |
| E04, E05, E06, E07, E09, E10, E12, E13, E16, E17, E18, E20 | No complete series. Each has a stopped row with the CAD reason |

## Inspect the warnings before printing

All 38 inputs were sliced. PrusaSlicer reported **54 manifold objects**
across the eight plates and 30 standalone STLs. Every plate retained
three objects and 5 mm separation. The largest coordinate deviation on
re-export was under 0.000011 mm. This measures the slicer round trip
of an existing mesh, independent of the CAD tessellation error.

**23 of the 38 jobs triggered stability warnings.** The CLI suggested
considering supports for all 23 and a brim for the 15 with low bed
adhesion. We kept both disabled for comparison. Review orientation and
the layer preview, then re-slice with your machine settings before
deciding whether to print. A quiet warning log does not prove printability.

| Selection | Files | Stability warnings in this run |
| --- | --- | --- |
| E01, E02 | All seven inputs for each | None reported |
| E03 | Plate and coupons 01–03 | Floating bridge anchors and loose extrusions |
| E08, E15 | Plate and coupons 01–03 for each | Low bed adhesion |
| E11 | Plate and coupons 01–03 | Floating bridge anchors, low bed adhesion, loose extrusions and long bridging extrusions |
| E14 | Plate and coupons 01–03 | Floating bridge anchors |
| E19 | Plate and coupons 01–02 | Low bed adhesion |
| E19 | Coupon 03 alone | None reported |

A plate warning can refer to individual objects. Read the CLI messages
on standard error alongside the estimates. We tested one slicer build.
We could not check a second independent slicer in this environment.

## How we checked the import

1. Rebuild the series from [pinned sources](README.md) with the same 24 mm
   starting width, 5% ceiling, required wall and −0.1, 0, +0.1 mm diameter
   changes. Compare every outcome against the CAD table. This includes an
   independent read of the 3MF package and comparison with all three STL
   meshes before calling the slicer.
2. Keep plate coordinates with `--dont-arrange`. Center each standalone
   STL with `--center 110,110` and require its bottom at Z = 0. Keep the
   design axes unchanged. Require one connected part per object,
   `manifold = yes`, matching facet counts and the original XYZ dimensions
   in PrusaSlicer's `--info` output.
3. For 3MF, `--info` reports object-local coordinates. Also ask PrusaSlicer
   for a placed STL with `--export-stl`. Compare each triangle corner in
   order with the source after translation only, preserving winding. Check
   each object's dimensions, bed contact and containment, plus at least
   5 mm between XY bounding boxes along the row. Use a 0.001 mm tolerance
   per coordinate, dimension and gap. A slicer that merely reorders
   triangles could fail this conservative check.
4. Slice the original input again with identical placement flags. Verify
   the profile overrides in each G-code footer and read the filament
   length in mm and normal-mode print time in seconds. G-code stays in
   a temporary folder. A failed comparison or missing estimate stops
   the audit with a nonzero exit.

Use PrusaSlicer 2.9.6 CLI defaults in a fresh data directory per input,
one thread and [these overrides](estimate.ini). The comparison uses a
220 × 220 mm bed, 220 mm maximum height, 0.4 mm nozzle, 1.75 mm filament,
0.2 mm layers including the first, two perimeters, four top and bottom
layers, 15% grid infill, no supports, skirt or brim. This is a comparison
profile. Check first-layer contact, islands, overhangs, support needs,
extrusion paths and machine limits yourself before printing. Passing
the import checks cannot establish whether every feature will print.

## Repeat

Use a Python interpreter with FreeCAD, Part and Mesh. The reference
environment used Linux x86-64, Python 3.14.8, FreeCAD 1.1.3 and OCCT 7.9.2.
Run from the checkout root. Omit the download step with a verified cache.

```sh
python3 benchmarks/enclosures/fetch.py ../enclosure-cache --fetch --cad
python3 benchmarks/enclosures/slice.py ../enclosure-cache > estimates.csv
diff -u benchmarks/enclosures/slicing.csv estimates.csv
```

Add `--slicer /path/to/prusa-slicer` if needed. For a shorter check add
`--case E01` and compare only the seven tray rows. The program visits cases
in source order, then the plate, coupons 01–03 and verified full parts
01–03. No upstream designs, meshes or toolpaths accompany the table.

In the CSV, `full_check` records the CAD outcome for the matching full
part, or the stopping reason for a series without a plate. The SHA-256
identifies the slicer input. Coordinates, extents, minimum separation and
maximum absolute triangle-coordinate error are in mm. Plate measurements
cover the whole layout. Blank fields do not indicate zero consumption.
