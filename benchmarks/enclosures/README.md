# A mounting hole and the stock beside it

[Selections](cases.csv) · [Screening log](excluded.csv) · [Source checker](fetch.py) · [Protected width search](SEARCH.md)

The tray of a small keypad has four insert bosses. To test the corner at
(−42, −42), keep a section of the adjacent outer wall as well as the bore.
E01 marks that section. Its 1 × 3 × 3 mm box should remain entirely inside
the solid after any crop or diameter change.

## Check one source

Run from the repository root with [FreeCAD Python bindings](../../USAGE.md#command-line).
Use a local cache outside the repository. The first command downloads the
original tray and checks the recorded selection. The second should list
Face29 with a 4.2 mm bore, 4 mm deep, pointing along +Z.

```sh
/usr/bin/python3 benchmarks/enclosures/fetch.py ../enclosure-cache --case E01 --fetch --cad
/usr/bin/python3 ribcut.py inspect ../enclosure-cache/1f428f8bf3b404fa2c14718cad8e0ad6f6776f8037fe3fef14f6e3387bbd1033.step
```

Omit `--case E01` to check all 20 selections in 15 upstream STEP files
(29,051,561 bytes). Omit `--fetch` for offline verification. Without `--cad`,
only source bytes are checked. A stale or damaged file stops the run. Inspect
the affected file and use a fresh cache to retry.

## How the parts were chosen

We looked for publicly available STEP designs of actual enclosures and
mounts with published terms, favoring 3D-printing projects. We screened
files up to 15 MB and selected distinct functional components. We skipped
mirror pairs, size variants, boards and loose fasteners. The screening log
groups project and assembly exclusions separately from individual files.
It covers the candidates considered for this sample, not every file in each
repository. This is a targeted sample, unsuitable for estimating success
rates on arbitrary models.

| IDs | Upstream design at the recorded revision | Features | Terms |
|---|---|---|---|
| E01–02 | [Hackpad](https://github.com/rishith-c/hackpad/tree/f2aff6fc5523c1abe242b8eeb0cabfe6107b6774) | Tray insert boss and corresponding top clearance hole | MIT |
| E03 | [MacroPad](https://github.com/landodoughty/MacroPad/tree/85014091aef73a7cdace1eb5db4abb9ceddc9ca5) | Shell post next to the outer wall | MIT |
| E04–05 | [Redox](https://github.com/Pastitas/Redox-neo-Case/tree/023dd962e7c08404e7b32ddf8088f112e12913e0) | Left base and top at one fixing point | CC0 1.0 |
| E06 | [PicoCalc modular back](https://github.com/Kelpiscool/PicoCalc-modular-back/tree/8705384c91544dfe7b7894fd65ba21ec1e8787c5) | Back panel mounting web | CERN-OHL-P-2.0 |
| E07–08 | [Smart USB Hub](https://github.com/UnexpectedMaker/um_smart_usb_hub_6/tree/ad38d1a1a99937b9bb671e9f4a2f4cab64c2f1db) | V2 case, recessed seat and long post | CERN-OHL-S-2.0 |
| E09–12 | [reBot DevArm](https://github.com/Seeed-Projects/reBot-DevArm/tree/9d07447379e8be2d68e8237dd3896e5c9411a776) | Two camera mounts, base link and stator housing | CERN-OHL-W-2.0 |
| E13–16 | [Meshtastic T-Beam](https://github.com/meshtastic/enclosures/tree/fcdb54dcad4aefe37ee7fd436129d76066cfb74c) | TE-Urban body and three mating K-TAC parts | CC BY 4.0 |
| E17–20 | [Penkesu](https://github.com/penk/penkesu/tree/6f41aca045205de2c44e62aad6f0885910db5539) | Tray, hinge cap, rail and display housing | MIT |

Each row links to the upstream terms. The checker downloads from the
specified revision only on request. No CAD files, extracted solids or
derived coupons are distributed here. Keep notices with local copies and
review the upstream terms before sharing anything you make.

## What is fixed before comparing widths?

- Each project counts as one family. Keep all four Penkesu components
  together for the final check. Set comparison rules on E01–16 before
  evaluating E17–20. Multiple successes from one project supply one family
  of evidence.
- Pick the recorded 1-based solid in FreeCAD's `Part.read(...).Solids`,
  then the recorded 1-based face **within that solid**. E13–20 are assembly
  components. Use `from benchmarks.enclosures import fetch` and
  `part = fetch.load(cache, row)` for a row from `fetch.rows()`. This selects
  a placed solid without fusion, healing, rotation or rescaling.
- Keep the original STEP pose, +Z up. Vectors give X Y Z in that order.
  The unit `axis` runs from `start_mm` along the cylinder for `depth_mm`.
  It need not point toward the opening. Plate placement may translate the
  part. This pose is a CAD control, without any claim of printability.
- Use the axis-aligned `box_min_mm` and `box_max_mm` corners to test the
  marked patch in source coordinates. Compare the **entire** volume of
  `fetch.box(row)` with its intersection with the tested part, within
  0.000001 mm³ absolute. The witness covers a local section only. Other
  stock or structural strength may still be lost.

The reference setup uses FreeCAD 1.1.3, OCCT 7.9.2 and Python 3.14.8.
The checker requires a valid solid with matching face count and volume,
one matching cylinder by location, direction and dimensions, the recorded
face number, and intact support stock. Stop and investigate differences
across kernels. A source check establishes eligibility for a trial.
It cannot establish a safe resize, connected coupon or physical fit.


## Can I replay an extracted part?

Use the original single-solid STEP for E01–12. Keep the byte hash of that
file for replay. For E13–20 the hash identifies the **assembly**. It cannot
stand in for the hash of an exported solid.

On the reference setup, RibCut at
[8f35d38](https://github.com/snopshot26/ribcut/tree/8f35d381336bc0e30b8fe97c4bc982eb47fdace3)
rejected all eight assembly components in `snapshot_selection` when writing
a standalone STEP and reading it back. The solid identity check failed
before any crop. The same check also rejected the E03 shell after a fresh
STEP export. Face32 still matched but the volume increased by about
0.04951 mm³. These parts remain in the source sample. Count snapshot
failures explicitly and stop replay if the source check fails.
