# How much stock survives a smaller crop?

[Inputs and source terms](README.md) · [All width attempts](repeat.csv) ·
[Revision checks](revisions.csv) · [Runner](repeat.py)

A complete bore can survive a cut that removes a nearby wall. On the
Hackpad tray (E01), reducing a 24 mm square to 18 mm saves 288 mm³ of
blank volume while keeping the entire 9 mm³ wall marker. At 12 mm the
bore still passes RibCut's checks and the marker is gone.

## Repeat locally

Use the [FreeCAD Python environment](../../USAGE.md#command-line) from
the repository root. Use a new directory for the source cache or reuse
the verified one. Only the first command needs network access.
For the revision comparison install FreeCAD's material library too
(`freecad-common` on the reference system). Without the default material,
creating a linked Part feature can fail with `Material not found`.

```sh
/usr/bin/python3 benchmarks/enclosures/fetch.py ../enclosure-cache --fetch
/usr/bin/python3 benchmarks/enclosures/repeat.py ../enclosure-cache --case E01
/usr/bin/python3 benchmarks/enclosures/repeat.py ../enclosure-cache > widths-local.csv
/usr/bin/python3 benchmarks/enclosures/repeat.py ../enclosure-cache --revisions --slicer "$(command -v prusa-slicer)" > edits-local.csv
```

Omit `--slicer` and its argument for the two CAD routes alone. Both scripts
check the STEP size and SHA-256 before using it. Compare the CSVs with
the reference tables above. Investigate any new refusal, face change or
missing patch before using a result. The reference uses
[RibCut 71b9197](https://github.com/snopshot26/ribcut/tree/71b91975c62a21a1607fb75e218e51d862778198),
Python 3.14.8, FreeCAD 1.1.3, OCCT 7.9.2 and PrusaSlicer 2.9.6.

## Design fixed before measuring widths

Use the pinned solid and face in the original pose on E01–16. Hold back
E17–20 as a family. Run 24 mm, 18 mm and then a separate 12 mm control
with the default diameter changes (−0.10, 0, +0.10 mm), no insert profile
and no automatic retries. The runner calls `trial_options` and
`prepare_trials` for each width. It checks the unresized blank.

1. Require one valid connected solid and exactly one matching bore by
   origin, axis, depth and diameter, using the [source tolerances](README.md).
   Face numbers in the blank may change. Check the ends and continuous
   stock on source and blank, including 0.4 mm beyond the largest radius.
2. Require valid Boolean results. The common volume of blank and support
   must equal the support volume within 0.000001 mm³. Subtracting the
   blank from the support must leave no solid and at most 0.000001 mm³
   in absolute volume. Repeat this check on the source. A missing box
   means stop even if the hole is intact.
3. For the primary comparison count at most one success per project.
   Require both widths to pass, a reduction greater than
   0.000001 mm³ from 24 to 18 mm and a retained volume of at most 50%
   of the source at 18 mm. Three distinct projects justify testing a
   bounded width search. Report separately how often a cut above 50%
   reaches that limit. Apply the same checks at 12 mm without using
   that control to qualify a project.

## What changed at each width?

| Width | Passed / 16 | Projects with a pass / 7 | Lost patch | Invalid solid | Source refusal |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 mm | 12 | 7 | 0 | 0 | 4 |
| 18 mm | 12 | 7 | 0 | 0 | 4 |
| 12 mm control | 6 | 3 | 5 | 1 | 4 |

All twelve pairs saved volume at 18 mm. The seven projects contributed
2 Hackpad, 1 MacroPad, 1 Redox, 1 PicoCalc, 1 Smart Hub, 2 reBot and
4 T-Beam parts. **Zero crossed the 50% threshold.** Every passing 24 mm
blank was already below 23%. A tighter limit can matter. For example, a
hypothetical 5% cap chosen after the run would reject E01 at 5.311168%
and allow 18 mm at 4.134129%. This illustrates a possible application
of the search. It supplies no evidence for choosing 5% as a default.

- E05 and E12 had unsupported ends. E07 and E10 had stepped bores.
  All four stopped before cropping at every width. Changing the
  width alone cannot fix these source checks.
- At 12 mm, E04 gave an invalid solid. E01 lost the whole marker.
  E02, E06, E09 and E11 lost part of it. Only E03, E08 and E13–16
  passed that control.
- E13–16 are assembly components. The whole comparison runs on the
  selected solids in memory. The [separate snapshot check](README.md#can-i-replay-an-extracted-part)
  accepted only E01, E02 and E05 among these sixteen in the earlier
  test. E05 fails the end check here. Keep the snapshot refusal even
  where the in-memory crop succeeded. A parent assembly hash cannot
  identify a standalone STEP.

These results justify testing an explicit search that preserves the
marker and stays as close to the request as possible. A search with a
50% limit should keep 24 mm for these twelve pairs. Remaining work
includes the held-out family, resize, export and physical comparison.
A smaller CAD volume alone cannot predict filament use, fit or strength.
Other ribs outside the marker may disappear.

## Repeat the same edit three ways

Use E01 at 24 mm. A is the upstream tray. B and C are synthetic local
edits. In B subtract a +Z cylinder of radius 2.15 mm, starting at
(−42, −42, −1) and extending 4 mm. In C move B and the marker by −6 mm
in X. This tests a changed diameter and a changed reference frame.
Each route starts from the same current solid. The target wall starts at
(−42, −42, −1) for A and B, then (−48, −42, −1) for C. Check +Z,
4 mm depth and diameters 4.2, 4.3 and 4.3 mm respectively.

**Manual replay.** Starting from the edited body, count one operation
per export, import, plane cut with side choice, box setup or adjustment,
Boolean creation, face selection, preview request, bore inspection or
marker inspection. Treat automatic recomputation as zero. Review the
resulting bore and complete marker on every attempt. Ignore steps shared
by all paths before cropping, including creating the edits. End at a
checked blank. These counts describe this recipe only. No operator was
timed. Record operator time separately from script wall time on a new run.

- **Slicer.** Export the full body as STL and import it. In source
  coordinates cut at X = −30 for A/B or −36 for C and Y = −30 for all
  three. Keep the smaller corner toward negative X and Y. The other
  two square boundaries lie outside the tray. Preserve orientation and
  account for bed placement. Inspect both rims and the marker.
- **Linked FreeCAD Common.** Create a 24 × 24 × 12 mm box at
  (−54, −54, −6). Intersect it with the body using Part Common. Keep
  the document and update the same body. Inspect both after each
  recompute. If C loses support, set box X to −60 and repeat both checks.
  An expression tracking the placement could avoid that adjustment.
- **RibCut.** Select the current inner wall and request a new 24 mm
  preview. Check the recorded bore and marked stock. The script supplies
  the expected geometry for each revision and independently checks the
  patch on the computed blank. The reference preview does not enforce
  this marker. Never apply a previous revision's trials to the new body.


| Route | A operations | B operations | C operations | Total | Operator time |
| --- | ---: | ---: | ---: | ---: | --- |
| Slicer | 6 | 6 | 6 | 18 | |
| Linked Common | 4 | 2 | 5 | 11 | |
| RibCut preview | 4 | 4 | 4 | 12 | |

The slicer route repeats two plane cuts on each of three imports.
The linked cut updates without rebuilding the box on B. On C the bore
survives but the stationary box loses all 9 mm³ of the marker. Count
two checks, one adjustment and two new checks. Recentering restores
the marker and the same CAD volume as RibCut. RibCut needs a current
face selection and preview on all three revisions. All three source
walls happen to be Face29 in this replay. These are headless geometry
checks with an illustrative manual procedure, without GUI timings or
a claim that any route is faster.

**What the slicer row verifies.** The script tessellates at 0.005 mm.
It maps each cutting axis in turn to bed Z, puts its minimum at zero,
runs PrusaSlicer `--cut`, reads the lower object from the exported 3MF
and reverses the transform. The retained mesh must be closed and
connected. On each expected rim, vertex heights and radii must match
within 0.0001 mm with angular gaps no greater than 0.2 radians. No
triangle bounding box may touch the marker. A ray from the center in
direction (−1, 0.1, 0.2) must first hit the outward-facing wall 0.5 mm
beyond the marker's minimum X. These checks are specific to this tray.
They cannot establish a unique analytic cylinder or a CAD Boolean
volume. Those CSV cells stay empty. FreeCAD rejected an attempted
solid reconstruction of the first sliced mesh, so the mesh checks
are reported separately.
