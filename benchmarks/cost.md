# Where does the time go when making three coupons?

[All 216 measurements](cost.csv) · [Interrupted attempt](cost-interrupted.csv) · [Timing code](cost.py) · [Staging check](cost_storage.py)

On four successful exports using build B, tessellation took a median **67.59%** of total generation time in this sample. The share is computed within each repeat after summing the four commands. Including the two refusals brings that share down to 53.53%. A planning-only speedup would miss that cost. On the larger E08 enclosure, reading the source alone took longer than tessellating its three coupons.

## Fixed cases and two earlier builds

A is [8f35d38](https://github.com/snopshot26/ribcut/tree/8f35d38). B is [71b9197](https://github.com/snopshot26/ribcut/tree/71b9197). These historical measurements predate the protected search and subsequent changes to geometry handling. The results describe these six pinned STEP selections only. E07 is a stepped-hole control. E06 passed planning on both builds but failed the volume check on export. Both refusals remain in the data.

Median times in ms for build B. Plan and generate are separate runs. End to end includes source loading, wall enumeration, generation and a separate verification of generated files. CPU uses that same scope. RSS is peak resident memory of the fresh process in MiB. Staged bytes are from a separate export.

| Case | Plan | Generate | Tessellate | End to end | CPU | RSS | Staged bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| E01 tray | 164 | 826 | 534 | 1,030 | 1,029 | 129.5 | 617,627 |
| 047 washer | 166 | 1,956 | 1,525 | 2,175 | 2,174 | 156.9 | 1,939,302 |
| 224 whole solid | 343 | 5,397 | 4,143 | 6,197 | 6,195 | 273.2 | 3,895,026 |
| E08 enclosure | 945 | 1,911 | 654 | 3,142 | 3,124 | 136.2 | 737,382 |
| E06 refused at resize | 2,448 | 2,618 | — | 4,541 | 4,541 | 122.5 | 0 |
| E07 refused at wall check | 81 | 87 | — | 342 | 342 | 101.4 | 0 |

Each build had 8 refusals in 48 measured plans and 16 refusals in 48 measured generation attempts. Compare elapsed command time within each pair by summing only cases accepted on both sides, then computing `100 × (B/A − 1)`. Planning changed by a median +2.54% (−7.34% to +10.48%). Generation changed by +3.07% (−8.41% to +9.80%). Both ranges cross zero. There is no consistent overall speed improvement here.

## How to repeat

From the root, prepare the [parts cache](README.md) and [enclosure cache](enclosures/README.md) and choose new output paths. Use Linux with FreeCAD Python bindings. The historical run used FreeCAD 1.1.3, OCCT 7.9.2, Python 3.14.8, Linux 7.1.5, Intel Core i7-9750H and 23 GiB of memory. Other applications were active.

```sh
mkdir ../engine-a ../engine-b
git archive 8f35d38 | tar -x -C ../engine-a
git archive 71b9197 | tar -x -C ../engine-b
taskset -c 2 /usr/bin/python3 benchmarks/cost.py ../parts-cache ../enclosure-cache ../engine-a ../engine-b results.csv --profile
/usr/bin/python3 benchmarks/cost_storage.py ../parts-cache ../enclosure-cache ../engine-b
```

* Every input is checked against its recorded digest. The same bore, requested 24 mm crop, `auto_width` and three diameter changes (−0.10, 0, +0.10 mm) are used on both sides. This is an API benchmark. Library startup and the parent driver are excluded.
* One warm-up pair numbered zero, followed by eight measured pairs with alternating AB/BA order. Each row gets its own process pinned to the same logical CPU. The filesystem cache stays warm. The first invocation stopped after row 199 with exit 143. We retained [the seven unfinished-pair rows](cost-interrupted.csv) separately and repeated that entire BA pair with the same code and inputs. No complete pairs were discarded.
* `operation_ms` measures the named call. The CSV separates import, face search, wall checks, cropping, resizing, STEP export, tessellation, mesh construction, STL writing and reopening. The instrumented substeps omit bookkeeping. Reopening checks volume, the directed bore and depth, file digests, mesh closure and all three labels. The fingerprint includes rounded reopened volumes, diameters and STL digests. For a refusal the status must also match.
* `cost_storage.py` checks logical file sizes immediately before the staging directory is renamed or cleaned up. Both builds produced the same byte counts in this check and no leftover directory on refusal. Individual runs can differ slightly in STEP header size. This excludes filesystem allocation, kernel buffers and temporary files internal to CAD libraries.
