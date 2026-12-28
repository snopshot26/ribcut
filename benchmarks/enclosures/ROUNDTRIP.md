# Which coupons can I apply to a whole enclosure?

Only the **E01 tray and E02 top** made it all the way through this particular check. For each one, all three STEP coupons, all three corresponding full parts and the three-object plate could be verified. A different selection, a wider crop or another CAD kernel can change the outcome.

[Every trial and refusal](roundtrip.csv) · [Fixed width vs search](strict-search.csv) · [Selections and sources](cases.csv) · [Audit code](roundtrip.py) · [Slicer estimates](SLICING.md)

## Follow the tray

The [E01 example](../../USAGE.md#keep-a-support-and-limit-volume) uses a wall beside Face29. At 24 mm the blank retained 5.31% of the tray by volume. A 21 mm square retained 4.70%, below the requested 5% cap. It still contained the specified wall section.

1. Previewing the cut checks the directed bore, the wall and the diameter changes. No STEP has been written at that point.
2. Generation writes the three 4.1, 4.2 and 4.3 mm trials into a temporary directory. Each protected STEP has to reopen as the intended solid. A failure discards the directory.
3. Replay uses the exact original STEP bytes and the trial manifest. We applied **each** variant independently, reopened its full part and compared the cropped result with the corresponding coupon.
4. We also packed the three coupon meshes onto one plate. Independent inspection of the 3MF confirmed units, translations, separation and triangle winding against the STL files.

## Keep the failures in the count

These are **20 preselected faces in 15 STEP files**, including multiple components from the same assembly. The four Penkesu selections had been reserved for the [earlier width experiment](SEARCH.md). This follow-up revisits those same cases.

| Last confirmed step | Selections | What stopped the next step |
| --- | --- | --- |
| Full replay of all three trials | E01, E02 | No further CAD step in this audit |
| Three coupons and a plate | E03, E08, E11 | A full part failed resizing or STEP verification |
| Three coupons and a plate, no verified source snapshot | E14, E15, E19 | An assembly digest cannot identify the exported component |
| Accepted preview | E06, E16 | The protected series failed when a STEP was reopened |
| No width met the constraints | E04, E09, E13, E18, E20 | See the rejected widths in the command output |
| No supported bore | E05, E07, E10, E12, E17 | A stepped wall or unsupported end |

The search retained less volume than the fixed 24 mm plan and delivered three verified trials for E01, E03, E08, E14, E15 and E19. The E19 rail went from 6.49% to 4.26% at 15 mm. The rail is a coupon-only result. A standalone source snapshot was refused. Blank volume cannot predict material use, print time or physical fit.

### What the stricter check caught

* **E03.** Both resized full parts failed the analytic volume check. Rewriting even the nominal full part increased the reported volume by about 0.04951 mm³. The STEP check now refuses that output as well.
* **E06.** The nominal coupon differed by about 0.0000205 mm³. That was inside the relative tolerance of the earlier width experiment, but outside the absolute 0.000001 mm³ used for replay.
* **E16.** At the unchanged diameter, the sum of the two sections differed from the whole by about 0.0000109 mm³. No partial series was left behind.
* **E08 and E11.** All coupons passed. We could not establish full STEP identity. A refusal means the shape could not be verified here. It does not prove that the source design is wrong.

On this Open CASCADE build, a Boolean operation on coincident cylindrical walls sometimes returned an invalid or empty intersection even for an exact copy. Where a directed bore is available, RibCut can split the solids through the bore axis and compare the two halves. Both halves need valid intersections, matching volumes and empty differences in both directions. Their volumes must add up to each original solid. The fallback cannot override an initial volume discrepancy or a valid partial overlap.

The separate audit [checks differences outside the bore envelope](../resize.py). Moving 0.125 mm³ of material on the E19 coupon while keeping the volume, selected wall and required box unchanged triggered a refusal. For closed STL meshes the audit checks vertices at both rims. These are sampled positions. There is no accuracy claim for surfaces between vertices.

## Reproduce

From the checkout root, use a Python interpreter that can import FreeCAD, Part and Mesh. This run used Linux x86-64, FreeCAD 1.1.3, OCCT 7.9.2 and Python 3.14.8. The public model downloads are optional when a verified cache is available.

```sh
python3 benchmarks/enclosures/fetch.py ../enclosure-cache --fetch --cad
python3 benchmarks/enclosures/search.py ../enclosure-cache > five.csv
diff -u benchmarks/enclosures/strict-search.csv five.csv
python3 benchmarks/enclosures/roundtrip.py ../enclosure-cache > trials.csv
diff -u benchmarks/enclosures/roundtrip.csv trials.csv
```

For one selection append `--case E01` to the last Python command before the redirect. The full comparison requires every row. Each input is checked against its pinned size and SHA-256. Requested width was 24 mm, the ceiling was 5% and diameter offsets were −0.1, 0 and +0.1 mm. The fixed-width column is a preview.

The CSV has one row for a stopped series or three rows after a complete export. Empty fields mean the step was never reached. A structured refusal can be a correct outcome, and its detail goes to standard error. A failed independent check on a delivered file exits unsuccessfully. `no_snapshot` means no verified source was available for that trial. The checked-in data contains measurements only. No source models are redistributed.
