# Why seven previews passed and the first trial failed

The [original run](adaptive.csv) exported 143 of the 228 [pinned inputs](parts.csv).
The [repeat](resize.csv) exported **150**, including all 143 earlier successes
at their previous widths. The same first face was used everywhere. Every
successful series reopened three STEP solids and three closed STL meshes
in FreeCAD. The 16 import or solid failures, 36 parts without a candidate
and 26 generation refusals remain in the denominator. The refusals comprised
13 unsupported ends, seven walls with insufficient stock and six stepped holes.

## The two causes

A preview with automatic width checks stock and connectivity before
changing any diameter. In the [earlier comparison](preview.csv), all seven
cases below passed that stage and then failed the volume check.

| Part | Face | Original diameter (mm) | Chosen width (mm) | Blank retained | Cause |
| --- | ---: | ---: | ---: | ---: | --- |
| 018 · MGN7C | 21 | 2 | 24 | 69.9943% | Shared face |
| 019 · MGN7H | 21 | 2 | 24 | 55.7887% | Shared face |
| 021 · MGN9C | 21 | 3 | 21 | 40.4663% | Shared face |
| 137 · M12 washer | 2 | 13.5 | 24 | 100% | Tangency |
| 170 · M14 washer | 2 | 15 | 24 | 100% | Tangency |
| 203 · M8 washer | 2 | 8.4 | 24 | 100% | Tangency |
| 219 · T8 housing | 7 | 10.2 | 24 | 52.2661% | Shared face |

**Shared face.** A Boolean cut can reuse faces of the blank and the source.
On this kernel, merging split faces with `removeSplitter()` could change the
input even when the returned solid was correct. On 018 the measured blank
lost 10.472 mm³ while the smaller hole should have added 0.766 mm³.
RibCut now refines a deep copy of the cut. The [two-hole plate
test](../tests/test_resize.py) checks both sides of a cylindrical seam,
including the serialized source and blank after each trial.

**Tangency.** Each washer has a 24 mm outside diameter. The 24 mm square
split the outer cylinder into four faces and the measured intersection
exceeded the entire washer by 0.000083 to 0.000087 mm³. When a crop gains
more than 0.000001 mm³, RibCut requires a valid empty solid difference
outside the prism and checks the refined intersection against the source
by volume and common volume, each within 0.000001 mm³. Only then can it
keep the whole solid. Changing the diameter still has to produce the
analytic volume change within the original absolute and relative tolerances.

Of the seven additions, **only 021** kept at most half the original volume.
This brings the total at or below that limit from 73 to **74 of 228**.
Its 24 mm crop disconnected, so the existing automatic search tried 21 mm.
The washers save no bulk material at this width. The 219 first face is a
central passage. The [other eight faces](mountings.csv) concern different
holes. Faces 9, 11 and 15 previously failed on shared geometry and face 14
was a successful control. Faces 8, 10, 12 and 13 still lack stock.
These additional choices never replace the first face in the count.

## Applying a trial made with an earlier engine

Copying a solid can change which triangles cover a planar face. This happened
on the [shipped bracket](../examples/trials/manifest.json) at Ø4.1 mm.
New trial manifests record `resize_method` as `isolated-cut-v1`.
For a series without that field, if the rebuilt STL hash differs, `apply`
can reproduce the older triangulation on a separate import of the verified
source bytes. It checks the volume change, rejects volume drift in the
inputs, compares the rebuilt solid with both the saved STEP and the current
coupon, and still requires the exact original STL hash. Only the normal
isolated calculation supplies the full part. An unknown method stops replay.

## Repeat the checks

Use the [cache and environment](README.md#scope-and-reproduction) and fresh
output names. The repeat used Linux x86-64, Python 3.14.8, FreeCAD 1.1.3,
OCCT 7.9.2, a requested width of 24 mm, automatic width, diameter changes
of −0.1, 0 and +0.1 mm, and no volume cap.

```sh
python3 -m unittest tests.test_resize tests.test_refusals
python3 benchmarks/corpus.py ../cad-cache ../current.csv --auto-width --workers 2
python3 benchmarks/resize.py ../cad-cache ../current.csv > ../replay.csv
diff -u benchmarks/resize-replay.csv ../replay.csv
python3 benchmarks/mountings.py ../cad-cache ../current-faces.csv
```

[The replay](resize.py) first compares all 228 result rows by file,
including candidate counts and first-face IDs. It requires an exact match
of the recorded row for every previous success. The original tables contain
no per-mesh digests. This comparison cannot establish byte identity with
historical exports. Use `--case 219` to restrict the extra CAD work to that
part after checking the tables. The older `preview.py` checks outcomes
against the historical table and should be used with its original engine.

[The trial table](resize-replay.csv) covers 33 coupons, 33 full parts and 11 plates across
the seven first faces and four additional 219 faces that passed preview.
They repeat each series on the original STEP
bytes, apply all three trials separately, and crop each reopened full part
back to the selected square. STEP checks cover the directed axis, bore
origin, diameter, depth, ends, radial stock and volume. Both directions of
the solid difference must leave no material outside the tested bore and
drill point envelope. When one Boolean operation is invalid, the audit repeats both differences on opposite sides of the bore axis and checks that each pair of halves preserves the original volume. See the [protected enclosure results](enclosures/ROUNDTRIP.md) for cases that cannot be certified. The original in-memory shape must retain its BREP
serialization after generation.

For both coupon and full-part STL, the check requires a closed mesh and
vertices on both rim circles within 0.00001 mm in radius and axial position.
Each rim needs 16 or more distinct angular samples and no gap over 30°.
The repeat found 419 samples per rim.
This tests the sampled vertices. It gives no tolerance guarantee between
them. Finally, an [independent 3MF reader](../test_plate.py) compares the
three coupon meshes to the original STL triangles, including winding, units,
translation, bed limits and separation. Rows are emitted only after the
whole series passes. A failed check exits with an error.

These are CAD and file checks. They cannot establish slicer behavior,
print accuracy, fit, strength or material consumption. A successful
preview alone still cannot guarantee that export or full-part application
will work.
