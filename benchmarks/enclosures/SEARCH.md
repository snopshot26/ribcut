# Can the crop keep this support and use less stock?

[All selections at 5%](search.csv) · [Four other caps](sensitivity.csv) · [Pinned sources and boxes](cases.csv) · [Run the check](search.py)

The Penkesu front rail (E19) has a neighboring feature we want in the test. A 24 mm blank kept 6.4944% of the source volume. Searching with a 5% ceiling tried 24, 21, 18, 30 and 15 mm. **15 mm retained 4.2594%**. That saves 2.235 percentage points of the original solid. All three reopened STEP coupons kept the complete box and the intended directed bore. A second box protruding just 0.08 mm³ outside this crop made both planning and generation refuse the entire search.

The percentage measures the connected **blank before resizing**. It does not predict filament, time, mechanical strength or fit. A box only protects the material you specify. Inspect the paths connecting that material to the bore before printing.

## What changed on reopening

The table below is the original search experiment. The [stricter repeat](ROUNDTRIP.md) checks protected STEP files against the same absolute volume threshold used for replay. E06 now stops before any files are delivered. Use [the current results](strict-search.csv) when checking a fresh checkout.

## One preselected limit

We fixed the requested width at 24 mm, the ceiling at 5%, the faces and the support volumes before using the four Penkesu parts. The first 16 selections were used during development. Success required three different families with less retained volume than an accepted fixed plan, including one in the reserved family. The search code was frozen at [10cd823](https://github.com/snopshot26/ribcut/tree/10cd823). No face substitutions.

| Outcome | Development | Reserved |
| --- | --- | --- |
| Less volume, three coupons reopened | E01, E03, E06, E08, E14, E15, E16 | E19 |
| Original width already valid | E02, E11 | — |
| No width met every constraint | E04, E09, E13 | E18, E20 |
| Stepped bore or unsupported end | E05, E07, E10, E12 | E17 |

Eight reductions across six families. All 30 exported coupons passed STEP and STL checks. A fixed plan can meet the cap while the search still refuses, as in E20. Planning a width alone does not guarantee the wall and support checks on all resized solids. A different candidate can be chosen even with a loose cap if a requested width fails another guard.

Separate sensitivity runs at 2%, 10%, 25% and 50% accepted 1, 11, 12 and 12 of the 20 selections. Those runs did not determine the main result.

## Reproduce

The commands below reproduce the historical tables on [10cd823](https://github.com/snopshot26/ribcut/tree/10cd823). For the stricter checks on the current branch, follow [the repeat instructions](ROUNDTRIP.md#reproduce).

From the root with FreeCAD 1.1.3 and OCCT 7.9.2 on Linux, use a fresh cache for the public originals or reuse a [verified cache](README.md).

```sh
/usr/bin/python3 benchmarks/enclosures/fetch.py ../enclosure-cache --fetch --cad
/usr/bin/python3 benchmarks/enclosures/search.py ../enclosure-cache > five.csv
diff -u benchmarks/enclosures/search.csv five.csv
/usr/bin/python3 benchmarks/enclosures/search.py ../enclosure-cache --caps 2 10 25 50 > other.csv
diff -u benchmarks/enclosures/sensitivity.csv other.csv
```

For E17–20 only, add `--split heldout`. The script rebuilds the blank, checks the hole and required radial stock, tests the box intersection and remainder, generates three diameter variants, verifies file hashes, reopens the solid and mesh and checks volume, the directed hole, support and mesh closure. A refusal reports zero successful coupons. Blank fields are unavailable comparisons. The fixed-width column is a plan, and `saved_pp` is the difference in percentage points. More than one rejection code can occur within a failed search. The CLI prints the individual reasons.

Assembly components are checked as isolated in-memory shapes. They are **not** accepted as standalone source snapshots for `apply` on the strength of this test. See the [round-trip limitations](README.md#can-i-replay-an-extracted-part).
