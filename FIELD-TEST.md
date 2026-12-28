# Does a coupon predict the fit of a full part?

This repository contains synthetic examples only. For each planned diameter,
compare two predictions against the **same full part**. Use the RibCut coupon
and a separate plain hole gauge, such as a standard printed block without
the housing rib. Give each its own fresh insert. A fit check cannot establish
pull-out strength, torque capacity or service life.

## Plan the series before measuring

In the macro, enable **Save source.step for later apply** before generating
trials. It is off by default. Keep this complete solid private. With the CLI,
keep the exact input STEP. Before printing, [apply each trial](USAGE.md)
to that saved source in a separate output folder. If STEP import or replay
fails, stop and resolve it first. Without the corresponding full parts
you cannot complete the comparison.

Copy [series-plan.csv](series-plan.csv), [fit-log.csv](fit-log.csv) and
[gauge-log.csv](gauge-log.csv) into a fresh folder. Keep one original trial
manifest per folder. With standard Python, run this first on the blank copies
(replace the folder names with yours).

```sh
python3 gauge.py examples/trials run/series-plan.csv run/fit-log.csv run/gauge-log.csv
```

Expect exit 3. Copy the printed manifest SHA-256 into the plan. Keep the
source STEP, selected face, manifest, gauge drawing and slicer projects.
Start a new folder for a revision, even if the diameters are unchanged.

Use **one plan row per series**. All fields are required. See the
[synthetic plan](examples/series-synthetic.csv) for formatting only.

- Give the series a code. In `builds`, list at least three independent
  build IDs separated by spaces, e.g. `B1 B2 B3`. Each build covers every
  manifest trial. For three diameters in three builds, plan nine coupons,
  nine gauges and nine full parts.
- Fix the insert part number and lot, printer, material and batch, bore
  orientation, saved slicer profile and gauge drawing revision. Match the
  gauge nominal diameter, hole type and depth to each trial. Hold the outer
  block dimensions constant. Change series if the configuration changes.
- In `method`, record the cooling interval, instrument, measuring depth,
  seating datum and sign, alignment check and installation procedure, or
  reference the saved procedure. Follow the insert manufacturer's process.
- In `acceptance`, set seating and tilt limits, treatment of borderline
  readings, cracks and raised rims, and grounds for an inconclusive verdict.
  Define when to decline a choice, including ties or insufficient evidence.
  Freeze the plan. Rerun the command to check the expected count before printing.

## Collect independent predictions

1. Give every specimen a random, unique code unrelated to diameter. Keep
   the code key private. Rotate bed positions between builds and record
   placement, actual print time and material per job. Keep failed jobs.
   Check sliced walls and seams at the boss and record any differences.
2. Measure each cooled bore and accessible wall before installation.
   Record resolution and depth. Score the coded coupons and gauges separately
   using the same criteria, without the diameter key or the other predictions.
   Photograph cracks, lean and raised rims. Keep a reason for every gap.
3. Freeze both sets of verdicts. Before making full parts, record a dated
   decision for each method in each build. Use the table below. Enter a
   trial ID or **no choice** and keep the reason.
   A missing observation is different from an observed but inconclusive fit.
4. Print the full parts for **every** trial, including rejections.
   Match the orientation and process, then measure and score full parts
   without seeing either prediction. Join by `series`, `build`, `trial`.
   Keep one row per specimen, using these files.
   - `fit-log.csv` takes only `coupon` and `part`.
   - `gauge-log.csv` uses the same fields except `kind`. Record one plain
     gauge per key. Its `verdict` is its independent prediction.

| Series | Build | Date | Coupon choice and reason | Gauge choice and reason |
| --- | --- | --- | --- | --- |
| | | | | |

## Fill in the log

Keep the exact headers and column order of the blank forms. Use UTF-8 and
comma separators. Quote fields containing commas. Each observation row
represents one specimen. Omit a missing specimen and keep any observed partner.
The coupon-only command `ribcut.py fit` includes every manifest trial in
every **observed** series and build,
even if both specimens are absent. A completely unrecorded build or series
cannot be inferred. Check the build list against your plan.

| Columns | Entry |
| --- | --- |
| `series`, `build`, `code` | Nonempty identifiers. Use the same build ID for the matched set within a series. Give every specimen a unique code across both logs. |
| `kind`, `trial` | `coupon` or `part` (full part), then the printed trial ID such as `01` or `1`. Only one observation of each kind per series, build and trial. |
| `nominal_mm` | Modeled trial diameter from the original manifest, within 0.000001 mm to accommodate floating-point rounding. |
| `bed_position` | Optional free text identifying the print location. |
| `measured_bore_mm`, `measured_wall_mm`, `depth_mm`, `resolution_mm` | Positive bore diameter, wall thickness, measurement depth and instrument resolution. |
| `seat_offset_mm`, `tilt_deg` | Signed seating offset using the series convention and angular deviation from 0 to 180 degrees. |
| `crack`, `verdict` | `yes` or `no`, then `pass`, `fail` or `inconclusive`. A pass requires `crack=no`. |
| `notes` | Explain any blank measurement, blank crack observation or inconclusive verdict. |

Use finite numbers with a decimal point where needed. Surrounding spaces in
data fields are trimmed. Identifiers and categories are case-sensitive. The
scorer supplies the verdict against the criteria defined in advance. A missing
measurement with an explanation can still accompany a definite verdict, for
example a visibly cracked specimen that could not be measured. Use
`inconclusive` whenever the available evidence cannot support a decision.

## Interpret the comparison

Run from the RibCut directory with standard Python. Keep one trial manifest per
log. The [synthetic example](examples/fit-synthetic.csv) demonstrates a false
accept and returns 1. It contains no physical measurements.

```sh
python3 ribcut.py fit examples/trials examples/fit-synthetic.csv
python3 ribcut.py fit examples/trials examples/fit-synthetic.csv --json
```

The report counts a pair as missing if either specimen is absent, then as
inconclusive if either verdict is inconclusive. All remaining pairs are
comparable. Agreement counts both passing and both failing pairs. A false
reject means the coupon failed while the part passed. The JSON
`agreement_rate` divides agreements by comparable pairs and is `null` if there
are none. Read the per-series and per-trial results alongside the overall
counts. The `pairs` array includes the input readings and verdicts, with
`null` for absent specimens. SHA-256 digests identify the input files.
The command checks trial IDs and diameter settings, without inspecting meshes
or verifying that the printed specimens came from those files.

| Exit | Meaning |
| --- | --- |
| 2 | Invalid input. Fix the error on stderr before interpreting any results. |
| 1 | At least one false accept in a valid log, even if other pairs are missing. Inspect that failure. |
| 3 | No false accepts, but an empty log, fewer than three builds in any series, a missing or inconclusive pair, or any false reject. |
| 0 | At least three builds in each series and matching pass/fail verdicts for every expected pair. |

Three builds are the minimum in this protocol. The command cannot check their
independence. Even perfect agreement can mean every specimen failed. This is
a descriptive comparison of the recorded builds, with no estimate of future
reliability, strength certification or recommended diameter.

## Check both predictions

Rerun `gauge.py` with the completed copies. Add `--json` to retain the plan,
readings, codes, gaps and file hashes. Keep this report private. This
[synthetic fit log](examples/fit-gap-synthetic.csv) and its
[synthetic controls](examples/gauge-synthetic.csv) return 1.

```sh
python3 gauge.py examples/trials examples/series-synthetic.csv examples/fit-gap-synthetic.csv examples/gauge-synthetic.csv
```

| Build / trial | What to inspect |
| --- | --- |
| 1 / 02 | Missing gauge. The coupon and part still count. |
| 2 / 03 | The coupon passed. The gauge and part failed. Inspect this false accept before relying on the coupon. |
| 3 / 02 | The gauge reading was inconclusive. |
| 3 / 03 | The part is missing. The two predictions can still be compared. |

Expect six complete triples out of nine and one disagreement among seven
binary prediction pairs. On the **same six complete triples**, five coupon
verdicts and six gauge verdicts match the full parts. These invented outcomes
provide no evidence that one method performs better.
Separate totals use different denominators when data are missing. The plan
keeps even wholly absent builds visible. Duplicate codes across files, repeated
keys within a specimen type, unplanned builds and mismatched manifests or
diameters are input errors (exit 2).

Either method falsely accepting a part gives exit 1. Otherwise, any gap,
inconclusive verdict, false reject, empty plan, fewer than three builds per
series or fewer than three diameters gives exit 3. Exit 0 means complete
recorded agreement, even if all specimens failed. The check cannot verify
independence, timing, scoring or the identity of printed parts. It never
selects a diameter.
