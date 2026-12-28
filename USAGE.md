# RibCut usage

Compare insert fit in a cutout of the actual part. The included example is a 64 × 44 × 3 mm plate with a rear lip, four mounting holes and a Ø9 mm boss supported on one side. Its blind Ø4.2 mm bore is 13 mm deep. The default crop keeps 24 × 24 mm of the plate, the boss and the portion of the rib inside that square.

## FreeCAD desktop

1. Extract `RibCut-FreeCAD.zip` into a new folder. In FreeCAD, open **Macro → Macros**. Record your current user macros location, then point it at the extracted folder containing both `RibCut.FCMacro` and `ribcut.py`. Open `examples/bracket.step` as a standalone solid at the document root.
2. Select the **inside curved wall** of the center hole. Choose **Macro → Macros**, select **RibCut.FCMacro** and click **Execute**. The list may also show `ribcut.py`, the engine loaded by the macro.
3. Check the nominal diameter in the dialog title, enter the square width, choose diameter or radius and enter signed changes separated by commas. RibCut uses millimetres even when FreeCAD displays inches. For the bracket, try 24 mm, **diameter** and `-0.1,0,0.1`.
4. Choose **Coupons only** for your first run. For a fixed width leave the adjustment and search controls off. **Adjust width for stock and connectivity** tries other sizes when needed. To protect a support use [Keep boxes](#keep-a-support-and-limit-volume). To print the trials together, check **STEP + STL + 3MF plate** and set your usable bed width, depth and gap.
5. To apply a trial later, check **Save source.step for later apply**. This is off by default. It saves the **complete selected solid** in the trial folder, so check what you share.
6. Review the actual blank before choosing a folder. Gray shows the source, green the blank, dashed orange the cut and blue the bore axis and required radial stock. Purple marks any required boxes. The two projections include hidden edges. On the example bracket, look for the one-sided sloping rib in the side view. The default square keeps about 22.43% of the solid. The 50% comparison is informational. **Cancel** or Escape leaves the document, selection and output untouched.
7. Choose a parent directory. The macro works on a copy and creates a new `RibCut` folder there, adding a number if necessary.
8. After testing, **clear the selection** and run RibCut again. Choose the saved trial folder, select the trial number and choose a parent directory. Open the full STEP in the new `RibCut-adjusted` folder to check the result. This uses the saved solid, so edits made in FreeCAD since the trial run are excluded.

Without a saved source, select the same wall again on the unchanged part, repeat the original settings and choose the matching trial number under **Also export full part?** This also works for older macro runs.

**Tested setup.** The desktop workflow was exercised in FreeCAD 1.1.3 on Linux (OCCT 7.9.2). Package checks on other operating systems do not exercise the FreeCAD dialogs. To check the extracted examples with standard Python alone, run `python3 ribcut.py plate examples/trials plate-demo` from the new folder. Expect `plate-demo/plate.3mf` with three objects and `plate-demo/manifest.json`.

**Return to a previous version.** Close FreeCAD, keep the original input and each complete run in separate locations, then reopen FreeCAD and restore the previous macro location. Keep the engine and macro from the same archive together. Use the original version to replay its own runs. Never overwrite a source STEP with a trial or adjusted part.

### How the saved solid is checked

RibCut reopens the exported STEP, checks the solid volume and its intersection with the selected solid, then finds one matching bore by start point, directed axis, depth and diameter. A mismatch or ambiguous match stops the run. The manifest records the original `selected_face` and the imported `face`, which can differ. The coupons, optional full part and plate come from the reimported STEP. Keep `source.step`, the manifest and numbered files together. A separate plate folder cannot be used for replay.

You can also apply a saved macro trial from the command line. From the RibCut repository, assuming you chose `demo` as the parent directory, run the following with FreeCAD bindings available.

```sh
/usr/bin/python3 ribcut.py apply demo/RibCut/source.step demo/RibCut demo/adjusted --trial 3
```

## Command line

Use a Python interpreter matching your FreeCAD build with FreeCAD, Part and Mesh available. For a Linux package, adjust PYTHONPATH to the folder containing FreeCAD.so. No GUI is needed.

```sh
export PYTHONPATH=/usr/lib/freecad-python3/lib
/usr/bin/python3 -c 'import FreeCAD, Part, Mesh; print(FreeCAD.Version())'
/usr/bin/python3 ribcut.py sample demo
/usr/bin/python3 ribcut.py inspect demo/bracket.step
```

Specify each setting once per command. Only `--keep-box` can repeat. Duplicate settings stop the command with exit code 2 before it reads inputs or creates output.

Inspect lists cylindrical walls with one-based face numbers, axis, starting point, diameter and axial depth. Choose the Ø4.2 mm wall on the Z axis. On the included STEP with FreeCAD 1.1.3 this is face 15. Check the number again after any model change or STEP reimport. Candidates undergo additional geometry checks during generation.

```sh
/usr/bin/python3 ribcut.py generate demo/bracket.step demo/trials --face 15 --width 24 --deltas=-0.1,0,0.1
/usr/bin/python3 ribcut.py generate demo/bracket.step demo/selected --face 15 --width 24 --mode radius --deltas=-0.05,0,0.05 --apply 3
```

Both commands make the same three diameters. Trial 01 is Ø4.1 mm, 02 is Ø4.2 mm and 03 is Ø4.3 mm. The second command also creates `full-03.step` and `full-03.stl` as an example selection. No physical fit result is implied. Use a fresh output directory for each run.

**Source checkout only.** Run `/usr/bin/python3 -m unittest discover -v` at the repository root. The tests skip CAD cases when FreeCAD is missing. The smaller FreeCAD bundle omits the test suite.

### Preview the crop before exporting

Use `plan` after `inspect` to see how much of the part a coupon would keep. Use the same face and trial options as `generate`, omitting the output folder and export options.

```sh
/usr/bin/python3 ribcut.py plan examples/bracket.step --face 15 --width 24 --auto-width
/usr/bin/python3 ribcut.py plan examples/bracket.step --face 15 --width 12 --insert cnc-m3x5.7
```

The first command reports a blind Ø4.2 mm bore, trial diameters of 4.1, 4.2 and 4.3 mm, and about **22.4%** retained. The JSON field `retained_percent` is 100 × `blank_volume_mm3` / `source_volume_mm3`, measured before resizing. A value near 100% means a trial could use almost the whole solid. This percentage cannot predict filament use or printing time. Compare `width_mm` and, with `--auto-width`, the attempted widths and reason below.

`plan` checks the selected bore, radial stock, crop connectivity and any insert depth requirement. It prints JSON without creating a trial folder, meshes or a replay manifest. Errors stop the command with a nonzero exit status. **A successful preview does not guarantee generation or fit.** Read `checked` and `unchecked` in the result. Only `--search-retained` also tests resized coupons and any insert walls during planning. Otherwise `insert.wall_checked` stays false until generation checks the resized parts. The preview does not write or reopen a STEP. It cannot prove that a mesh will close or that the printed part will fit. Repeat the options with `generate` to make the trials.

For automated exports, add `--max-retained 50` to `generate` to reject a blank that keeps more than half the source volume. The Python option is `max_retained=50`. This optional limit accepts percentages above 0 and up to 100. It applies after width selection, before resizing or creating output files. It never silently trades away nearby supports to meet the limit. Use `plan` to review another width if necessary.

### Read a refusal

Try `python3 ribcut.py plan examples/bracket.step --face 15 --width 3` on the supplied bracket. The CLI exits with status 1. The macro shows the same reason when you select this wall and enter 3 mm with automatic adjustment off.

```text
[narrow_crop] Face15 Crop too narrow. Widths tried (mm): none. Use a width above 5.1 mm or enable --auto-width.
```

The face number identifies your original selection, even when saving a new STEP snapshot changes face numbers. Here the stock check stopped the run before the first cut. A constrained search also lists candidates rejected for insufficient width before a cut. RibCut never switches to another hole.

| Code | What to inspect |
| --- | --- |
| `step` | Section the bore at both ends to locate the second diameter. |
| `insufficient_wall` | Check the full depth for slots and thin walls out to the reported radius. A wider crop cannot restore missing material in the source. |
| `unsupported_end` | Check the rim for a chamfer, a partial cone or a thin end. |
| `disconnected_crop` | Locate the bridge between fragments and compare its position with the widths tried. |
| `volume_mismatch` | The resize changed more or less volume than expected. Inspect nearby features and repeat with a wider cut. A successful plan alone cannot clear this check. |
| `step_roundtrip` | The exported STEP could not be matched to the CAD solid. No output folder was committed. Inspect the source and try another width. Do not print an older file as a substitute. |
| `retained_limit` | Preview a narrower cut and check the ribs before trying another export. |
| `support_loss` | Inspect the indicated box in model coordinates. Check the cut and the largest trial bore. |
| `bore_changed` | Compare both ends, directed axis, diameter and depth with the selected wall. |
| `no_acceptable_width` | Read the rejection at each width and compare a fixed width with the same boxes. |

In Python, catch `ribcut.Refusal` (a subclass of `ValueError`) to record the stable `code`, `face`, `attempted_mm` tuple, `message` and `action`. The face is absent until one is selected. Use the code for decisions. Allow other exceptions to fail a batch, including a plain `ValueError` from the CAD kernel. The benchmark scripts continue after a model refusal and stop on unexpected errors. The historical corpus runner also recognizes the recorded STEP reader failure on 008 and exact per-file messages when replaying older engines.

### Adapt the crop width

By default the CLI and macro use a fixed width. To let the CLI adjust it, add `--auto-width` to `plan` or `generate`. The Python equivalents are `plan(shape, face, auto_width=True)` and `generate(shape, face, output, auto_width=True)`.

```sh
/usr/bin/python3 ribcut.py generate examples/bracket.step demo/adaptive --face 15 --width 24 --auto-width --plate
```

RibCut tries the preferred width (default 24 mm) first. If it is too narrow for the largest required stock or insert wall, RibCut begins 0.02 mm above that limit. The crop stays centered on the selected bore and aligned with its axis.

If the intersection splits into multiple solids, RibCut tries narrower squares in eighths of the starting width down to the limit plus 0.02 mm. If those fail, it tries 1.25, 1.5 and 2 times the starting width. The first connected crop wins. The search tries at most 12 distinct widths and can miss a usable width between attempts. RibCut never keeps just one fragment of a split crop. Other failures, including insufficient stock, unsupported holes, insert wall and bed errors, still stop the run.

Check the resulting reinforcement and footprint before printing. A wider cut can include the entire part. The manifest gives the chosen `width_mm`, the preference in `auto_width.requested_mm`, and each tested width in `auto_width.attempted_mm`. The `reason` is `requested`, `expanded` for a small starting size, or `disconnected` after a split. Standalone `plate` preserves this record. `apply` uses the chosen width directly and checks the saved coupon as usual.

### Keep a support and limit volume

Mark a solid portion of a rib or wall with **Keep boxes (mm)**. Use two opposite corners in model coordinates, in the order `xmin ymin zmin xmax ymax zmax`. For the bracket, enter `8 -1 3.1 9 1 7`. Use spaces between numbers, decimal points and a semicolon between boxes. Leave **Search up to** off to check just the requested width. Set it to **20%** to try the nearest acceptable width. Starting at 24 mm, the example keeps the box at 21 mm with about 18.58% of the original volume.

```sh
/usr/bin/python3 ribcut.py plan examples/bracket.step --face 15 --width 24 --keep-box 8 -1 3.1 9 1 7 --search-retained 20
/usr/bin/python3 ribcut.py generate examples/bracket.step demo/guarded --face 15 --width 24 --keep-box 8 -1 3.1 9 1 7 --search-retained 20
```

Repeat `--keep-box` to require several regions. In Python use `keep_box=[[8, -1, 3.1, 9, 1, 7]], search_retained=20`. Use increasing bounds with each span above 0.0000001 mm and volume above 0.000001 mm³. RibCut checks the entire box on the original and blank, then on each resized coupon and any generated full part. It compares the intersection volume to within 0.000001 mm³ and rejects any solid remainder after subtracting the part from the box. A small box protects only that region. Inspect the rest of the rib and test the finished part.

`--search-retained` requires a box and a percentage above zero and at most 100. The cap applies to the blank before resizing, with equality accepted to a relative tolerance of 1e-12. Use boxes separately from `--auto-width`. Use the search separately from `--max-retained`, which remains a final limit on a single selection.

The search checks the requested width and the automatic candidate set above, ordered by absolute distance from the request, narrower first on ties. It stops at the first passing width, at most 13 distinct candidates. It can miss intermediate solutions. It repeats the bore, stock and connectivity checks and tries the diameter changes in memory, including insert checks when specified. This can take longer than an ordinary plan. Export, meshing and bed layout can still fail.

Read `width_search` for the cap, retained percentage, attempts and ordered `rejected` entries. On failure, the error lists rejected widths and reason codes. In Python the `no_acceptable_width` exception also carries `rejected`. Standalone `plate` copies these settings without measuring stock. `apply` uses the chosen width and rechecks the support, any search cap and the saved trial against the original source.

Every coupon with a keep box and every full part must pass a STEP check before its output folder appears. RibCut reopens the file, compares the solids, checks the directed bore and verifies required stock and boxes again. A higher precision source or a different crop may help when the CAD kernel cannot reproduce the shape. A width search stops on this failure. Ordinary coupons without boxes still require a separate check of the saved STEP before use. The [enclosure audit](https://github.com/snopshot26/ribcut/blob/main/benchmarks/enclosures/ROUNDTRIP.md) follows each trial through application.

### Try a keypad tray

Use the [current source ZIP](https://github.com/snopshot26/ribcut/archive/refs/heads/main.zip) or an extracted bundle containing `benchmarks/enclosures/fetch.py`. The older v0.7.0 bundle lacks the checker and width search.

The optional download is the [Hackpad tray by rishith-c](https://github.com/rishith-c/hackpad/blob/f2aff6fc5523c1abe242b8eeb0cabfe6107b6774/production/Bottom.step) ([upstream MIT license](https://github.com/rishith-c/hackpad/blob/f2aff6fc5523c1abe242b8eeb0cabfe6107b6774/LICENSE)). Only `--fetch` downloads missing inputs. For E01 the checker verifies 99,690 bytes and SHA-256. With `--cad` it also checks the solid, bore and wall section. Use the interpreter from [Command line](#command-line) and fresh output paths.

```sh
/usr/bin/python3 benchmarks/enclosures/fetch.py tray-input --case E01 --fetch --cad
tray=tray-input/1f428f8bf3b404fa2c14718cad8e0ad6f6776f8037fe3fef14f6e3387bbd1033.step
/usr/bin/python3 ribcut.py inspect "$tray"
```

Look for Face29, Ø4.2 mm, depth 4 mm at (−42, −42, −1) pointing along +Z. The box below protects 1 × 3 × 3 mm of the outer wall beside the boss. **Expect a refusal** on the first attempt. The 24 mm blank retains 5.31% of the tray by volume. `retained_limit` exits with status 1 and leaves no `tray-rejected` folder.

```sh
/usr/bin/python3 ribcut.py generate "$tray" tray-rejected --face 29 --keep-box -49 -43.5 -0.5 -48 -40.5 2.5 --max-retained 5
```

Let the search try nearby widths, keeping the same wall and cap. On FreeCAD 1.1.3 a 21 mm square retained 4.70%. Open `tray-trials/plate.3mf` in a slicer. Rehearse trial 03 on the full solid in a separate folder, then inspect `tray-full/full-03.step`. This checks a Ø4.3 mm export. It cannot tell you which diameter fits your insert.

```sh
/usr/bin/python3 ribcut.py generate "$tray" tray-trials --face 29 --keep-box -49 -43.5 -0.5 -48 -40.5 2.5 --search-retained 5 --plate
/usr/bin/python3 ribcut.py apply "$tray" tray-trials tray-full --trial 3
```

As a control, `/usr/bin/python3 ribcut.py plan "$tray" --face 29 --width 12 --keep-box -49 -43.5 -0.5 -48 -40.5 2.5` must fail with `support_loss`. A narrower cut would remove the wall section.

## Size a heat-set insert

Use `python3 ribcut.py inserts` to list supported parts without FreeCAD. Match the exact insert to the [CNC Kitchen dimensional guide, page 2](https://cnckitchen.com/s/CNCKitchen_Heat-Set-Insert-Dimensions-and-Design-Guidelines.pdf#page=2). Inserts with the same thread can require different holes. All dimensions below are in mm.

| Profile ID | Length L | Insert Ø D1 | Pilot Ø D2 | Minimum wall W | Blind depth | Through depth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `cnc-m2x3` | 3.0 | 3.6 | 3.2 | 1.3 | 4.0 | 3.0 |
| `cnc-m3x5.7` | 5.7 | 4.6 | 4.0 | 1.6 | 6.7 | 5.7 |
| `cnc-m4x8.1` | 8.1 | 6.3 | 5.7 | 2.1 | 9.1 | 8.1 |

RibCut requires at least L of straight wall for a through hole and L + 1 mm for a blind hole. A conical drill point adds no usable straight depth.

With `generate --insert`, RibCut checks the **entire straight depth** of each resized full part and coupon, even if you export only coupons. Its conservative rule requires uninterrupted material from the trial bore to an outside radius of **max(D1, largest compensated trial diameter) / 2 + W**. For the default M3 trials this is 4.6 / 2 + 1.6 = 3.9 mm. The crop must therefore be at least 7.8 mm wide and the part must contain that ring on every side. A slot, cavity or thin spot can fail the check even beyond the insert length. Widen the crop for a coupon failure. For a full-part failure, inspect the surrounding geometry in CAD.

RibCut subtracts the resized solid from that required ring and rejects any remaining solid. This check is subject to CAD kernel tolerances and excludes the drill point and material below the bore. The separate 0.4 mm radial stock guard protects the resize operation in all modes. Neither check establishes printed wall thickness, fit or strength.

After checking the face number with `inspect`, generate three trials for the M3 × 5.7 insert.

```sh
/usr/bin/python3 ribcut.py generate examples/bracket.step demo/m3 --face 15 --insert cnc-m3x5.7 --plate
```

Trial 02 uses D2. Trials 01 and 03 test an experimental ±0.1 mm on **diameter**. Here the original Ø4.2 bore becomes Ø3.9, Ø4.0 and Ø4.1 mm. Only the center is the published pilot. Confirm fit by printing and testing. If you select trial 02, use `/usr/bin/python3 ribcut.py apply examples/bracket.step demo/m3 demo/m3-full --trial 2`.

For a measured bias, set `--compensation` to the modeled diameter minus the printed diameter in mm. For example, if a Ø4.00 mm test hole prints at Ø3.92 mm, try `--compensation 0.08 --insert-step 0.05` to generate Ø4.03, Ø4.08 and Ø4.13 mm. A negative correction shrinks all three diameters. Use measurements from the same material, printer, orientation and process. RibCut applies no automatic material correction. The default correction is zero.

Profile selection is available on the command line. Use either `--insert` or manual changes via `--mode` and `--deltas`. The usual [precision limits](#precision) apply. The trial, standalone plate and applied manifests retain the `insert` profile, source link, hole type, step, correction and target diameters. Signed `input_deltas_mm` still refer to the original bore. Keep the original run for replay.

New insert runs record `insert.wall_checked` as true and `wall_outer_radius_mm` as the required outside radius. The catalog and older insert runs have `wall_checked` set to false. Both `plate` and `apply` accept those older runs and validate the recorded settings. Standalone `plate` copies the original status without measuring geometry. `apply` verifies the bore type and checks the selected trial’s full part, reconstructed coupon and saved coupon STEP against the wall rule, even for older runs. A successful applied manifest records the new check. Manual runs have no insert wall requirement.

## Repeat trials on a changed STEP

Use `revise` with the **old STEP**, its **original trial folder** and the **new STEP**, in that order. A saved macro `source.step` also works as the old STEP. The first command reads the files and prints a comparison. It creates no new folder. For a dry run, use the full bracket with a 4.3 mm pilot as a second revision.

```sh
/usr/bin/python3 ribcut.py revise examples/bracket.step examples/trials examples/trials/full-03.step
```

On FreeCAD 1.1.3 the center wall changes from Face15 to Face18. Its depth remains 13 mm. The comparison shows about **8.68 mm³ removed**. The three targets stay at 4.1, 4.2 and 4.3 mm, so the diameter adjustments become −0.2, −0.1 and 0 mm.

Read `previous_bore`, then check each candidate’s start, directed axis, dimensions and `options` against the new model in CAD. If `ambiguous` is true, compare **all** the candidates. A repeated rib or a mirrored part can make different bores look alike. Stop if you cannot identify the intended wall. Even a single candidate requires confirmation. Copy its `face` and `confirm` values into the following command in place of `N` and `CODE`.

**A single match can be the wrong hole.** Suppose a blind bore at X = 15 mm now opens on the opposite side. A new bore at X = −18 mm opens in the original direction. Only the new bore passes the direction filter. You may see `ambiguous: false` and `same_local_solid: true` together, with a −33 mm shift. Check the location against a fixed feature on the part. If you meant the reversed bore, stop and select it in a new `generate` run.

```sh
/usr/bin/python3 ribcut.py revise examples/bracket.step examples/trials examples/trials/full-03.step demo/revision-B --face N --confirm CODE
```

The code belongs to that candidate and comparison. Review again if the source files, previous manifest or comparison change. Choose a fresh folder outside the old run. Keep the new STEP alongside your new trial set. The new manifest records its own source hash and links to the previous source and manifest under `revision`. The command never carries forward a full-part selection. Print and test the new coupons as a separate series before using `apply` with the new STEP and new trial folder.

### What transfers

- Manual mode keeps the target diameters in order and recalculates signed diameter or radius changes. Insert mode repeats the profile, compensation and step. The usual depth, stock, spacing and wall rules still apply.
- A fixed cut keeps its width. Automatic adjustment and protected search restart at the **requested** width. Check the resulting cut again. Keep boxes translate by the bore’s `shift_mm` in model coordinates. Review their new corners carefully, especially when a rib moves independently of the bore. RibCut never rotates or reflects a box.
- Recorded volume caps and any combined plate’s bed size and gap carry over. Older runs did not save `--max-retained`. If `options.max_retained` is null and you need that limit, use `generate` with the limit explicitly set.

### How to read the comparison

RibCut checks the previous source hash and resolves the old wall by geometry. It lists new walls with the same directed axis and either the same start or the same diameter and depth. Tolerances are 0.000001 mm for lengths and 0.00000001 per axis component. A reversed axis or a simultaneous move and size change can leave no match.

At the previous cut width, RibCut aligns each candidate by translation and intersects the two blanks. `removed_mm3` and `added_mm3` include changes to the bore itself. `same_local_solid` means both volumes are within 0.000001 mm³ of zero. This check covers only that crop. A candidate without a comparable connected blank has no confirmation code. For a different orientation, unsupported comparison or new support location, inspect the new STEP and start a separate run with `generate`.

The comparison reads the previous settings. It does not verify the old printed pieces or predict fit. Confirmation runs generation checks again and can still fail. An earlier trial set cannot be applied to a changed STEP.

## Apply a printed trial

Keep the original STEP and the CLI trial folder together. After testing the coupons, use the number on your chosen specimen. For example, if trial **03** fits, run this from the RibCut directory with FreeCAD available.

```sh
/usr/bin/python3 ribcut.py apply examples/bracket.step examples/trials demo/adjusted --trial 3
```

The new folder contains `full-03.step`, `full-03.stl` and `manifest.json`. Open the full STEP to check the Ø4.3 mm center bore and all four Ø5 mm mounting holes. The manifest links the full part to the source and original trial manifest by SHA-256. It records the original and resolved face numbers, selected trial files, hashes, diameter and signed diameter change. The source and trial files stay untouched. An existing output folder stops the command.

Use the original `generate` folder, even if you printed from a separate `plate` folder. RibCut checks the source and selected STEP and STL hashes, then finds one matching bore by start point, directed axis, diameter and depth. It checks stock for the recorded trial range, reconstructs the chosen crop and compares it with the saved STEP solid and STL. Keep the same FreeCAD build when possible. A change in tessellation can make the reconstructed STL differ byte for byte and stop export.

If your build cannot reproduce the bundled example, run `inspect` on `examples/bracket.step`, generate a fresh trial folder using the reported center face and use that folder for the dry run.

If a check fails, restore the original files or generate and test a fresh set. Editing a hash or re-exporting the source breaks the link to the printed trial. Use the same FreeCAD build for desktop replay as well.

## Compare coupon and full-part fit

Use standard Python with `ribcut.py` and `fit.py` together. Copy
[fit-log.csv](fit-log.csv), enter one row per specimen using the
[field protocol](FIELD-TEST.md#fill-in-the-log), then supply the original trial
folder and your completed CSV. Use `--json` for the raw pairs and counts by
series and trial.

```sh
python3 ribcut.py fit demo/trials my-fit-log.csv
python3 ribcut.py fit demo/trials my-fit-log.csv --json
```

A coupon pass paired with a full-part failure returns **1**. Invalid input
returns **2**. Incomplete evidence or a false reject alone returns **3**.
Agreement across every trial and at least three builds per series returns
**0**, including when every specimen failed. See the
[worked example and decision rules](FIELD-TEST.md#interpret-the-comparison)
before interpreting the result.

## Print a trial plate

From the repository root, package the sample trials with standard Python. This command reads the run’s `manifest.json` and numbered binary STLs. It leaves the original folder untouched. You can repeat it with another bed size and a fresh output folder without running FreeCAD.

```sh
python3 ribcut.py plate examples/trials demo/plate --bed 220 220 --gap 5
```

For a new FreeCAD run, add `--plate` to `generate`. Either workflow defaults to 220 mm along X, 220 mm along Y and 5 mm between coupons. Supply positive finite bed dimensions and a gap of at least 0.01 mm. Use a rectangular area clear of clips, purge lines and other obstacles. Allow space for brims and supports.

```sh
/usr/bin/python3 ribcut.py generate examples/bracket.step demo/combined --face 15 --plate --bed 180 180 --gap 6
```

Open `plate.3mf` in your slicer as separate objects. Select your printer and process settings. Disable automatic arrangement and rotation. Verify the preview before printing, especially if the source has a tilted base. The plate contains only the numbered coupons. Even with `--apply`, the adjusted full part stays in its own STEP and STL files.

On the default bed, the sample occupies **82 × 24 mm**. Looking down with +X to the right and +Y up, read the row from left to right.

| Slicer object | X range (mm) | Y range (mm) |
| --- | --- | --- |
| Trial 01 · Ø4.1 mm | 69–93 | 98–122 |
| Trial 02 · Ø4.2 mm | 98–122 | 98–122 |
| Trial 03 · Ø4.3 mm | 127–151 | 98–122 |

The plate exporter requires one connected mesh surface per coupon. Use the standalone STEP and STL files for parts with fully enclosed cavities. The packer checks diameter labels against the recorded settings and verifies the mesh hashes. Keep the original manifest with the run. It cannot independently remeasure a bore from a replacement manifest and mesh.

RibCut centers a grid using the largest trial width and depth, fills each row along +X and starts the next row at higher Y. For example, `--bed 50 50 --gap 2` puts the first two bracket trials in row 1 and the third at the left of row 2. Each object moves by translation alone until its lowest vertex sits at Z = 0. A grid that exceeds the bed, a changed STL hash or a failed mesh check stops export and leaves no partial run. Check Z clearance, bed contact, supports and the slicer’s final placement yourself.

Use the `plate.objects` list in the output `manifest.json` as a pickup map. Each entry records the trial ID, diameter, object name, one-based row and column, source STL hash, XYZ translation, placed minimum corner and size in mm. The manifest also stores the 3MF hash and footprint. A standalone plate run includes the source manifest hash. Label each coupon before lifting it from the bed. The names exist in the file only.

## Reading and printing a run

- STEP and STL pairs use numbered filenames in input order and retain the source coordinates. If you import individual STLs, use mm and arrange them by translation with automatic rotation disabled.
- Match the planned build orientation, material, walls, infill and slicer settings. Check the sliced base and overhangs. A coupon changes heat flow and structural support at its cut boundaries. Verify the chosen fit on a full part.
- `manifest.json` records face number, geometry, FreeCAD version, inputs, volumes in mm³ and SHA-256 digests for exported files. Each trial's `delta_mm` is a **diameter** change. The CLI hashes the original STEP. The macro hashes the saved `source.step` if enabled and otherwise leaves `source_sha256` null. STEP timestamps and hashes can vary between runs.

## Geometry limits

The crop is a full-length square prism centered on and parallel to the bore axis. It preserves the original coordinate frame. Enlarge the width to include more reinforcement or reduce it to exclude other features. A disconnected crop fails.

Use one valid solid and a straight, complete, unsplit cylindrical hole. Through holes need planar openings. Blind holes need a planar opening and either a flat bottom or a complete conical drill point. Resizing removes stock or fills and redrills the selected bore, including any supported point. The engine checks for a complete ring with 0.4 mm radial stock beyond the larger of the nominal and requested radii. This geometry check cannot establish minimum printable wall thickness. It probes 0.1 mm past each end and checks volume changes. Avoid stepped, intersecting, tapered, countersunk and threaded holes. The checks cannot recognize every unsupported feature. Inspect exported STEP before fabrication. Assembly structure, feature history and material metadata are outside the export scope.

### Blind holes with drill points

Select the cylindrical wall. RibCut accepts a single untrimmed cone sharing the full circular rim and ending on the bore axis, with a 90° to 150° included angle. It checks that the point is empty and the surrounding cylinder of stock extends at least 0.1 mm past the deepest original or requested apex. A truncated cone, a countersink or a nearby cavity inside this stock envelope will fail the check.

The cylindrical depth and included angle stay fixed. **Widening the hole moves the tip deeper.** For a Ø3 mm hole with a 7 mm straight wall and a 90° point, the original total depth is 8.5 mm. A Ø3.1 mm trial reaches 8.55 mm. Check clearance below the point before using the full part.

In `inspect` and the manifest, `depth_mm` is the straight wall length. For pointed holes the manifest also gives the original point depth, included angle and direction toward the apex in `drill_point`. Add each trial’s `point_depth_mm` to the straight wall length to get its total depth.

### Precision

Use a spacing of at least 0.01 mm between trial diameters and from the nominal bore for nonzero changes. RibCut refuses STL exports if the floating-point coordinate spacing exceeds 0.005 mm. Translate distant source geometry closer to the origin in CAD before extracting the samples.
