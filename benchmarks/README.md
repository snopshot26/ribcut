# What happens on 228 real STEP files?

**[150 of 228 series exported in the repeat](resize.md)**, up from 143 with the original adaptive crop. All seven first-face failures after preview now pass. The [new table](resize.csv) uses the same inputs and face choices. The rest of this page records the earlier experiments.

RibCut cuts a square around a selected bore. A fixed 24 mm window can split a retaining ring, miss the stock around a large washer or keep the entire part. We ran the same files twice and kept every rejection.

[Input files and SHA-256](parts.csv) · [Fixed width](fixed.csv) · [Adaptive width](adaptive.csv) · [Preview vs export](preview.csv) · [Paired timings](times.csv)

For three-trial exports, [see eight matched pairs and a 228-file replay](reuse.md). The largest gain came on part 224. One refusal became slower.

## Which parts produced three usable CAD files?

| Outcome | [v0.7.0](https://github.com/snopshot26/ribcut/tree/v0.7.0) fixed 24 mm | [Original auto width at 24 mm](https://github.com/snopshot26/ribcut/tree/8f35d38) |
| --- | ---: | ---: |
| Three trials exported and reopened | **91** | **143** |
| Rejected during generation | 85 | 33 |
| No complete internal cylindrical face | 36 | 36 |
| Import or solid validation failed | 16 | 16 |
| All files | 228 | 228 |

All 91 prior successes passed. **38** additional parts needed a larger starting width. **13** needed a different width to keep a connected cut. One additional linear guide (015) passed at the original width after switching to FreeCAD's indexed mesh constructor. That change also avoids building three Python vertex references per triangle.

A success requires all three STEP solids to reopen with matching volume, a cylindrical wall of the target diameter and original depth, and all three STL meshes to reopen as closed according to FreeCAD. These checks cover **429 STEP and 429 STL exports** on the first adaptive run. They do not establish that a mesh slices well, a complete part can be regenerated, or a printed insert will fit. See the [paired physical test protocol](../FIELD-TEST.md).

## Would a coupon save material?

| Input | Observation at 24 mm | Selected width | Original volume retained before resizing |
| --- | --- | ---: | ---: |
| 022 · MGN9H slide | Disconnected | 21 mm | 31.03% |
| 034 · DIN 471 retaining ring | Disconnected | 3 mm | 9.03% |
| 192 · M20 flat washer | Too narrow | 26.92 mm | 8.44% |
| 224 · GT2 pulley | Connected | 24 mm | 100% |

**47 of the 143 successful crops retained effectively the entire part** at four decimal places. Use `plan` first. If keeping at most half the original volume is a requirement, add `--max-retained 50` to `generate`. This would exclude 70 of the 143 successful cases in this sample. The benchmark did not set a cap. Solid volume alone cannot predict print time, supports or filament usage.

### Can the next hole rescue a failed mounting?

On the [8f35d38 engine](https://github.com/snopshot26/ribcut/tree/8f35d38),
the first candidate produced a reopened coupon at or below half volume on
**73 of 228 inputs**, including **0 of 18 mountings**. The first bore can
be a shaft passage. A different bore may test an entirely different fit.

We inspected [all 31 candidates](mountings.csv) on six rejected mountings.
Of the **25 extra faces**, 16 ended in chamfers, five lacked stock and
three failed a volume check. Only **219, face 14** produced three reopened
trials, keeping 28.89% of the source. Its mirror, face 15, failed.
These are observations about individual faces. Selecting a different
hole requires a new decision by the designer. The first-face counts
above are unchanged.

With the cache described below, run these scripts from the repository
root. The first command checks file hashes and joins the historical
tables. The other two need FreeCAD. Use the engine revision above to
reproduce the original failures.

```sh
python3 benchmarks/funnel.py ../cad-cache
python3 benchmarks/mountings.py ../cad-cache ../faces.csv
python3 benchmarks/mountings_cases.py
```

### What a preview can miss

[Preview and export](preview.py) each imported the source again for the 176 files with a candidate. Both used the same preselected face and automatic width. The order switched every file. The preview rejected 26 files and accepted 150. Of those, **seven failed during resizing** when the solid volume changed unexpectedly. For the other 143 the width decisions and trial diameters agreed. Check the final export before sending work to a slicer.

Summed over this single pass, previews took **27.22 s**, compared with **85.30 s** for generation attempts. Preview skips resizing, final wall checks, meshing and export. These are different operations. The figures exclude initial face discovery, reopening exported files and temporary directory cleanup after successful exports.

### Did export itself get faster?

[Fixed-width comparison](speed.py) uses every tenth successful baseline file starting at the first, ten files in total. Both versions imported each part, enumerated its candidates and exported the same three trials at 24 mm. One warm-up pair was excluded. Six measured pairs alternated execution order per part. The median total for ten parts was **14.16 s** on v0.7.0 and **13.53 s** with the new crop and mesh paths. The earlier adaptive build finished earlier in four of six pairs. All 180 paired STL hashes matched and trial volumes agreed. The measurement preceded the extraction of the shared preview code and optional volume cap.

The spread between runs exceeded the difference between medians. Treat the speed result as inconclusive. The coverage gain and the ability to reject oversized work before meshing are the practical reasons to use this version.

## Scope and reproduction

Use the [repeat instructions](resize.md) on the current checkout. Use the historical engine above for the archived preview and export outcomes.

The sample uses every `.step` or `.stp` file under [Mechanical Parts in this FreeCAD library revision](https://github.com/FreeCAD/FreeCAD-library/tree/398e28462638aa1ce4d234d187b169a271d557bf/Mechanical%20Parts) whose path includes a directory named Mountings, Pulleys, Bearings, Standoff, Nuts, T-nuts, Washers or RetainingRings. **153 of 228 are washers.** Related part sizes are correlated. This is a fastener-heavy geometry test, unsuitable for estimating success rates on printer enclosures or arbitrary STEP assemblies.

The manifest was fixed before the first run. Both algorithms used the first candidate in FreeCAD face order, even if a later candidate might work. Candidate counts and face IDs matched across revisions. The default diameter changes are −0.1, 0 and +0.1 mm. Face order can vary with the CAD kernel. Check the selected wall when working on your own model.

Run from this repository with [FreeCAD Python bindings](../USAGE.md#command-line). Use fresh output paths. The first command that reads the corpus downloads only the 228 listed inputs and verifies their hashes. The remaining commands use the same local cache.

```sh
git clone --depth 1 --branch v0.7.0 https://github.com/snopshot26/ribcut.git ../ribcut-070
/usr/bin/python3 benchmarks/corpus.py ../cad-cache ../fixed.csv --engine ../ribcut-070 --fetch --workers 3
/usr/bin/python3 benchmarks/corpus.py ../cad-cache ../adaptive.csv --auto-width --workers 3
/usr/bin/python3 benchmarks/preview.py ../cad-cache ../preview.csv
taskset -c 1 /usr/bin/python3 benchmarks/speed.py ../cad-cache ../ribcut-070 ../times.csv
```

The timing scripts use the committed result lists to keep the same inputs and face choices. Recorded on Linux x86-64, Intel Core i7-9750H, FreeCAD 1.1.3 and Python 3.14. Only the paired fixed-width timing was pinned to one logical CPU. Other work ran on the host. Remove `taskset -c 1` if unavailable. Results depend on machine load and the CAD kernel.
