# Does a coupon predict the fit of a full part?

This is a test plan. There are no physical results in this repository yet.

Use one insert part number and lot, one printer, one material batch and one
saved slicer profile per series. Keep the source STEP, trial manifest, slicer
project, printer settings, cooling time and measurement method with the log.
Define acceptable seating depth, alignment tolerance and visible defect
criteria before inspecting any specimens. Follow the insert manufacturer's
process for the actual hardware.

1. Generate all three insert trials. Record the selected face and keep a private
   map from randomized specimen IDs to trial numbers. Preserve the orientation
   and local toolpaths of the full part as closely as possible. Check the sliced
   walls and seams. Record differences at the boss.
2. Print at least three independent sets, rotating bed positions between sets.
   Record every failure. Measure the cooled bore and accessible wall before
   installation. Record instrument resolution and measuring depth. Use a fresh
   insert for each specimen. Photograph cracks, lean and raised rims.
3. Have a second person score the coded pieces without the diameter key.
   Record the predicted choice or no acceptable trial before printing full parts.
4. For each diameter, use the same source snapshot and apply that trial to the
   complete part. Repeat the measurements and scoring with the same criteria.
   Pair by build and diameter. Include rejected and ambiguous trials.
5. Report the number of comparable pairs, both passing, both failing, false
   accepts (coupon passed, part failed), false rejects and missing pairs. Show
   raw readings beside the verdicts. A single false accept warrants inspecting
   local cooling and stiffness before relying on that coupon geometry.

Use one row per specimen in [fit-log.csv](fit-log.csv). Keep the diameter
and trial columns hidden from the scorer. Leave missing readings blank and give
the reason in notes. A fit check cannot establish pull-out strength, torque
capacity or service life.

## Fill in the log

Copy the [empty template](fit-log.csv) and keep its exact header and column
order. Use UTF-8 and comma separators. Quote fields containing commas. Each row
represents one specimen. Omit a missing specimen and keep any observed partner.
The report includes **every manifest trial in every observed series and build**,
even if both specimens are absent. A completely unrecorded build or series
cannot be inferred. Check the build list against your plan.

| Columns | Entry |
| --- | --- |
| `series`, `build`, `code` | Nonempty identifiers. Use the same build ID for the matched set within a series. Give every specimen a unique code across the entire file. |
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
