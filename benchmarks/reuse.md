# Can the three coupons share mesh work?

**The four successful jobs together took 24.14% less wall time** at the median of eight paired repeats. Individual reductions ranged from 19.98% to 27.58% for that sum. Most of the benefit came from part 224. The volume rejection on E06 took longer in every pair.

[All 216 timings](reuse-pairs.csv) · [Base replay](reuse-base.csv) · [Candidate replay](reuse-candidate.csv) · [Check the tables](reuse.py) · [Profiling that led here](cost.md)

## What changed

In a plain three-trial job with a nominal diameter, RibCut first exports the nominal coupon on a private copy of the blank. When refining the other two, it copies the triangulation of unchanged faces along with the geometry. This reuses work only inside a single export. The labels, manifest and plate keep the requested order. The mesh setting stays at 0.005 mm. See FreeCAD's [shape copy](https://github.com/FreeCAD/FreeCAD/blob/1.1.3/src/Mod/Part/App/TopoShapePyImp.cpp#L1664-L1694) and [tessellation](https://github.com/FreeCAD/FreeCAD/blob/1.1.3/src/Mod/Part/App/TopoShape.cpp#L3605-L3622) implementations.

Inserts, protected support boxes, generation with a full part, different trial counts and series without the nominal diameter continue to mesh each coupon separately. The timing result does not cover the [protected enclosure search](enclosures/SLICING.md). Planning never writes a mesh.

## Where the time went

Wall time in seconds includes loading the STEP file, listing candidates, generating the three variants and independently reopening and checking the output. Library startup is outside the timer. A and B columns are medians. Compute the reduction **inside** each pair as `100 × (A − B) / A` before taking the median. A negative value means B was slower.

| Selection | A, s | B, s | Median reduction | Range, % |
| --- | ---: | ---: | ---: | ---: |
| E01 | 1.37 | 1.26 | 4.71% | −1.49 to 11.75 |
| 047 | 3.03 | 2.30 | 23.53% | −5.29 to 33.91 |
| 224 | 9.29 | 5.72 | 38.69% | 31.59 to 39.74 |
| E08 | 3.61 | 3.56 | 2.64% | −6.69 to 6.20 |
| **Sum of successes** | **17.36** | **12.88** | **24.14%** | **19.98 to 27.58** |
| E06, volume mismatch | 5.72 | 6.61 | −19.51% | −31.20 to −5.54 |
| E07, stepped bore | 0.37 | 0.35 | −2.87% | −29.35 to 23.91 |
| Sum of all attempts | 23.47 | 19.84 | 13.37% | 9.90 to 17.73 |

E06 now pays for the nominal export before a resized variant fails. Temporary files are discarded. Across the 48 measured generation attempts per build, 32 succeeded and 16 stopped. Every pair matched on result and work fingerprint. We required a lower successful-job sum in **all eight pairs** and no regression on the geometry controls before adopting this change.

* Over the same four successes, median total CPU went from 17.21 to 12.75 s (paired reduction 25.36%). Inside `generate` alone it was 14.55 to 9.98 s of wall time (29.78%). Per repeat the highest process RSS of the four had medians of 282,614 and 243,824 KiB. Total output size stayed at 7,189,400 bytes.
* Separate `plan` trials succeeded 40 times in 48 per build. The median reduction over five successful plans was 2.14% with a range from −7.37% to 46.55%. There is no consistent planning gain.
* Linux 7.1.5 x86-64, Intel Core i7-9750H, 23 GiB RAM, FreeCAD 1.1.3, OCCT 7.9.2 and Python 3.14.8. Fresh processes pinned to logical CPU 2 on a shared host. The OS file cache was left warm. Other applications, functional checks and periods of memory pressure affected wall times. We kept every measured pair, including the slow planning run. Pair 0 was the designated warm-up. Pairs 1–8 alternate AB and BA for each operation and file. The driver ran without `--profile`, so zeros for the detailed internal phases mean those probes were off.

## How much did the choice of parts matter?

After the experiment, we left out each successful selection in turn and recomputed the total generation time for the other three in each pair. The original four-part comparison above remains the primary result. The [table checker](reuse.py) prints all four recalculations from the same eight pairs.

| Omitted selection | Median reduction for the remaining three | Range, % | Faster pairs |
| --- | ---: | ---: | ---: |
| 047 | 25.10% | 19.72 to 28.47 | 8 of 8 |
| 224 | 12.52% | −1.70 to 14.46 | 7 of 8 |
| E01 | 26.12% | 22.32 to 29.01 | 8 of 8 |
| E08 | 31.58% | 24.79 to 33.42 | 8 of 8 |

Removing part 224 roughly halved the median reduction. One of those eight repeats got slower. Measure a representative batch before applying the four-part estimate to your own exports.

## Same parts, same checks

We repeated the [first-wall selection](resize.md) on 228 pinned files. All 143 earlier successes and the seven recovered by the resize change exported again. The other 78 kept the same selection, status and reason. Each run checked that the source stayed unchanged, the manifest matched its files, the STL mesh was closed and each reopened STEP recovered the directed bore, depth and volume.

For each success, [the replay](reuse_check.py) hashes three file digests in manifest order. All **450 STL files** matched across builds. The STEP `DATA;` sections change because OCCT assigns serials to exported products in write order. The `step_data` column preserves that difference. The `stable` column replaces just the counter in two matching names of the form `'Open CASCADE STEP translator 7.9 N'` before hashing. It matched for all 150 series. Neither comparison substitutes for the original file hashes used by `apply`. A successful series still cannot guarantee a verifiable full part. See [the separate replay and its refusals](enclosures/ROUNDTRIP.md).

## Reproduce

From the repository root, verify and summarize the saved tables with Python 3.11+.

```sh
python3 benchmarks/reuse.py
```

To repeat the CAD experiment, use a full clone and the [parts](README.md) and [enclosure](enclosures/README.md) caches. Use fresh output paths. A is [7623313](https://github.com/snopshot26/ribcut/tree/762331398337d500b5e7bb495cbfd4be9308a129). B is that same API with only [the measured patch](reuse.diff). Later command-line validation changes are outside the timed code.

```sh
mkdir ../base ../candidate
git archive 762331398337d500b5e7bb495cbfd4be9308a129 | tar -x -C ../base
cp ../base/ribcut.py ../candidate/
patch -d ../candidate -p1 --fuzz=0 < benchmarks/reuse.diff
sha256sum ../base/ribcut.py ../candidate/ribcut.py
taskset -c 2 /usr/bin/python3 -B benchmarks/cost.py ../cad-cache ../enclosure-cache ../base ../candidate ../pairs.csv
/usr/bin/python3 -B benchmarks/reuse_check.py ../cad-cache ../base ../base.csv
/usr/bin/python3 -B benchmarks/reuse_check.py ../cad-cache ../candidate ../candidate.csv
python3 benchmarks/reuse.py --pairs ../pairs.csv --base ../base.csv --candidate ../candidate.csv
```

The expected engine SHA-256 values are `a3ad6524ebfb04612de63a957485b3300083ac86fb10f21c6741fba61c2c308e` and `76008f22b312c5404f816a82280c6d3f529037368c66bf676df9db81b6df9396`. An initial untimed B audit stopped after 163 rows under memory pressure. We restarted from the first input. All 163 rows matched the complete repeat. Rebuilds on a different CAD version can change face order or triangulation, so compare within one environment.
