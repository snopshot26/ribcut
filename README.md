# RibCut

**Print the mounting boss before committing to the whole enclosure.** Select an insert hole in FreeCAD. RibCut keeps the nearby base and ribs, then exports a set of small test pieces with different bore diameters.

[**Rotate the models and download a trial**](https://snopshot26.github.io/ribcut/) · [**Download all three trials in one 3MF**](https://snopshot26.github.io/ribcut/bracket.3mf) · [FreeCAD bundles](https://github.com/snopshot26/ribcut/releases) · [Changes and upgrade guide](CHANGELOG.md) · [Setup](USAGE.md#freecad-desktop) · [Headless workflow](USAGE.md#command-line)

[![The source bracket and its 24 mm square cutout rotate together. Both have a hollow boss and a reinforcement on one side.](assets/coupon.gif)](https://snopshot26.github.io/ribcut/)

## Try it in FreeCAD

1. Extract `RibCut-FreeCAD.zip` for v0.8.0 from [Releases](https://github.com/snopshot26/ribcut/releases) or the [current source ZIP](https://github.com/snopshot26/ribcut/archive/refs/heads/main.zip) into a new folder. Follow the `USAGE.md` in that folder. The v0.7.0 bundle predates the preview and tray example. Point **Macro → Macros** at the folder containing `RibCut.FCMacro`. Open `examples/bracket.step` and select the inside curved wall of the central Ø4.2 mm bore.
2. Run **RibCut.FCMacro**. Keep 24 mm, diameter changes `-0.1,0,0.1` and **Coupons only**. Enable **Save source.step for later apply** to keep a private copy of the whole solid.
3. Check the rib and **22.43%** retained volume in the preview. Choose an output parent. In the new `RibCut` folder, open `02.step` to check the nominal coupon. [Replay a trial on the full solid](USAGE.md#freecad-desktop) with the selection cleared.

**Try a real enclosure.** [Keep the wall of a keypad tray](USAGE.md#try-a-keypad-tray) under a 5% volume cap. The initial 24 mm cut must stop. A 21 mm cut passes and exports a plate. [Compare slicer estimates](benchmarks/enclosures/SLICING.md) before committing to a print.

## Check the cut before committing to three prints

[**See 228 real STEP files, including failures**](benchmarks/) · [Preview guide](USAGE.md#preview-the-crop-before-exporting) · [Current source with macro](https://github.com/snopshot26/ribcut/archive/refs/heads/main.zip)

On 228 mostly small mechanical parts, v0.7.0 with a fixed 24 mm cut produced three verified trials on **91**. An earlier adaptive build with indexed mesh export raised that to **143**. [Fixing the resize step](benchmarks/resize.md) brought it to **150**. Only **74** of those 228 parts met a 50% volume cap. Preview yours before spending time on a print.

For housings, [follow 20 protected cuts from preview to STEP and 3MF](benchmarks/enclosures/ROUNDTRIP.md). A coupon can be usable even when a full part cannot be verified.

On four successful unprotected jobs, [reusing mesh work](benchmarks/reuse.md) cut their combined generation time by a median **24.14%** over eight paired runs. Most of the gain came from one part. A volume rejection got slower. Protected cuts use a separate path.

From the extracted folder, [set up FreeCAD](USAGE.md#command-line) and check the face number with `inspect`. For the included bracket on FreeCAD 1.1.3, try the following.

```sh
python3 ribcut.py plan examples/bracket.step --face 15 --auto-width
python3 ribcut.py generate examples/bracket.step trials --face 15 --auto-width --max-retained 50 --plate
```

The preview keeps **22.4% of the bracket's solid volume**. The second command stops before resizing if the chosen crop keeps more than half. In the macro, enable **Adjust width for stock and connectivity** to let RibCut retry a split crop. Review the chosen width and surrounding ribs before printing.

## Choose a pilot hole for a specific insert

Run `python3 ribcut.py inserts` to see the supported CNC Kitchen M2 × 3, M3 × 5.7 and M4 × 8.1 parts. Match the exact variant to the [manufacturer’s dimensions](https://cnckitchen.com/s/CNCKitchen_Heat-Set-Insert-Dimensions-and-Design-Guidelines.pdf#page=2). Check the face number with `inspect` before generating trials with FreeCAD.

```sh
python3 ribcut.py inspect examples/bracket.step
python3 ribcut.py generate examples/bracket.step m3 --face 15 --insert cnc-m3x5.7 --plate
```

This M3 trial plate tests **3.9, 4.0 and 4.1 mm**. The middle trial uses the published pilot diameter. The existing bracket demo below uses the original CAD diameter as its center. If a 4.00 mm hole prints at 3.92 mm on your machine, try `--compensation 0.08` with that same process. [Check minimum wall thickness and depth](USAGE.md#size-a-heat-set-insert) before printing. With an insert profile the CLI checks straight depth, machining stock and a continuous ring of material in both the coupon and the full model. The default M3 profile requires material out to a 3.9 mm radius along the straight bore. Verify printed dimensions and fit using the [paired trial protocol](FIELD-TEST.md).

## Did the coupon predict the full part?

A coupon that fits while the full part fails is a **false accept**. Run the following comparison without FreeCAD. The [synthetic log](examples/fit-synthetic.csv) contains nine matched pairs and one deliberate false accept. Expect exit 1.

```sh
python3 ribcut.py fit examples/trials examples/fit-synthetic.csv
```

For your own trial, start with [fit-log.csv](fit-log.csv) and follow the [measurement protocol](FIELD-TEST.md). Match each build and diameter to its own full part. The report separates false accepts from false rejects and identifies missing observations. No physical print results are included.

To compare a plain hole gauge with the coupon, [plan the series](FIELD-TEST.md) before printing. Try the included synthetic control. Look for the 4.3 mm false accept in build 2 and the missing full part in build 3. Expect exit 1.

```sh
python3 gauge.py examples/trials examples/series-synthetic.csv examples/fit-gap-synthetic.csv examples/gauge-synthetic.csv
```

## Start with the bracket

A generic diameter gauge gives the same wall around every hole. This bracket has a reinforcing rib on just one side. I wanted to test that geometry before printing the rest of the part.

Open the [3D workbench](https://snopshot26.github.io/ribcut/), switch between the original and Trial 02, then try **Top**. The cutout keeps the bore depth, the material underneath it and the portion of the rib within the crop. You can download every model without installing FreeCAD.

| Model | Bore | Solid volume | Files |
| --- | ---: | ---: | --- |
| Original bracket | 4.2 mm | 10,848.7 mm³ | [STEP](examples/bracket.step) · [STL](examples/bracket.stl) |
| Trial 01 | 4.1 mm | 2,442.0 mm³ | [STEP](examples/trials/01.step) · [STL](examples/trials/01.stl) |
| Trial 02 | 4.2 mm | 2,433.6 mm³ | [STEP](examples/trials/02.step) · [STL](examples/trials/02.stl) |
| Trial 03 | 4.3 mm | 2,424.9 mm³ | [STEP](examples/trials/03.step) · [STL](examples/trials/03.stl) |

Trial 02 has **77.6% less solid volume**. The three trials together have about **32.7% less** than one original bracket. Print time and filament usage depend on slicing. The samples have been checked in CAD and have yet to be tested on a printer.

## One plate, three independent objects

[Open the example plate](https://snopshot26.github.io/ribcut/bracket.3mf) in a slicer. The three objects are named by trial and bore diameter. The [layout file](docs/layout.json) maps each position to its STL digest. Identify the specimens before removing them from the bed. Auto-arrange can change the order.

Already have a RibCut run? Repack it with Python alone. Use a fresh output folder.

```sh
python3 ribcut.py plate examples/trials print-run --bed 220 220 --gap 5
```

The command checks the numbered meshes against the manifest and rejects a grid that cannot fit. Open `print-run/plate.3mf`. Only the trial coupons are included. Verify height, build surface, clearances and print settings in the slicer.

**Round-trip check.** PrusaSlicer 2.9.6 imported three independent objects. Exporting the plate to STL with its placement preserved gave three closed parts, 10,254 triangles and an 82 × 24 × 15 mm bounding box. [Reproduce this check](tools/check_slicer.py) with `python3 tools/check_slicer.py` and PrusaSlicer on PATH.

## Apply a tested bore without retyping dimensions

For a trial set generated from a STEP file by the CLI, keep the original file and the complete trial folder. After testing the labelled pieces, select the ID. Here is a dry run with the included example and an interpreter with FreeCAD bindings.

```sh
python3 ribcut.py apply examples/bracket.step examples/trials chosen --trial 3
```

Open `chosen/full-03.step` and inspect the Ø4.3 mm bore in the full bracket. The corresponding STL and a record of the selection are in the same folder. RibCut checks the source and selected files, finds the bore by geometry and rebuilds the coupon before changing a copy of the full part. The recorded face number alone cannot identify a hole.

Use the same FreeCAD build as the trial run. Different triangulation can prevent verification. For desktop runs, save a source snapshot as shown below. [Replay checks and limits](USAGE.md#apply-a-printed-trial)

**Changed the enclosure?** [Review the new revision](USAGE.md#repeat-trials-on-a-changed-step) before making fresh trials. Try `python3 ribcut.py revise examples/bracket.step examples/trials examples/trials/full-03.step`. The pilot has grown to 4.3 mm. Check the candidate wall and nearby material, then confirm your choice to repeat the same three diameters. Test the new coupons before applying a result to that revision.

## Use your own part

1. Put [RibCut.FCMacro](RibCut.FCMacro) and [ribcut.py](ribcut.py) in the same FreeCAD macro directory. Open a standalone STEP solid.
2. Select the inside cylindrical face. Run the macro, choose a crop width and enter signed adjustments in millimetres. Check whether you selected diameter or radius.
3. Choose **Coupons only** and enable **STEP + STL + 3MF plate**. Enter the usable bed size and gap. Check the layout in the slicer before printing.
4. Check **Save source.step for later apply**. This saves the complete selected solid. Keep the trial folder together and share only the files you intend to disclose.
5. After the fit test, clear the selection and run the macro again. Choose the saved folder, the trial number and a destination. Open the adjusted STEP in the new folder and confirm the fit on the real assembly.

The original document can be closed. RibCut works from the saved geometry and leaves later document edits untouched. For example, applying Trial 03 to the saved bracket changes the center bore to Ø4.3 mm and leaves all four Ø5 mm mounting holes in place. [Desktop steps and limits](USAGE.md#freecad-desktop)

For automated runs, start with `python3 ribcut.py inspect examples/bracket.step` using an interpreter with FreeCAD bindings. The [CLI guide](USAGE.md#command-line) covers selection and generation.

## Try a drilled bore from another CAD library

Download the [15 mm M3 standoff from FreeCAD-library](https://github.com/FreeCAD/FreeCAD-library/blob/398e28462638aa1ce4d234d187b169a271d557bf/Mechanical%20Parts/Fasteners/Standoff/Hex-Standoff-M3-15mm-Male-Female.step) as `standoff.step`. This part exercises the drill point handling. It illustrates a CAD operation, without specifying a fit for a threaded insert.

```sh
python3 ribcut.py inspect standoff.step
python3 ribcut.py generate standoff.step checks --face 12 --width 4.2 --apply 3
```

Confirm the selected face first. FreeCAD 1.1.3 assigned face 12 to the Ø3 mm bore with a 7 mm cylindrical section. The three exported STEP files reopened at Ø2.9, 3.0 and 3.1 mm. All kept the 90° included angle. The cone depths changed to 1.45, 1.50 and 1.55 mm respectively, so the largest bore reaches 0.05 mm deeper. Check available material before applying a trial to a full part.

## How the geometry is checked

[The engine](ribcut.py) intersects the solid with a square prism aligned to the bore axis. Shrinking a hole requires adding material before cutting it again. The expected volume change accounts for the cylinders and any conical drill points. RibCut checks that change, validates connected solids and rejects open meshes.

The [test suite](test_ribcut.py) reopens exported STEP and STL files, measures the diameters, probes the remaining rib and base, and repeats the operation on a rotated hole. The [manifest](examples/trials/manifest.json) ties the exports to the input and settings.

**Limits.** Use straight cylindrical bores with planar ends or a complete coaxial drill point (90° to 150° included angle). Read the [geometry limits](USAGE.md#geometry-limits) for unsupported shapes and precision checks. Cutting changes stiffness and cooling. A successful trial cannot establish the strength of a full assembly.

## Verify a release

[Distribution checks](https://github.com/snopshot26/ribcut/actions/workflows/distribution.yml) rebuild the archives and compare every attached file byte for byte on release publication. The package test compiles the macro, reads the insert catalogue and builds a three-object plate on Linux, Windows and macOS. The separate Linux geometry suite uses FreeCAD. The example 3MF and layout are copied from the tagged checkout.

Starting with v0.6.0, check out the matching tag on Linux with Python 3.12. Download all release assets into `downloaded/`, excluding GitHub's automatic source archives. From a clean checkout and fresh environment run

```sh
python tools/distribution.py rebuilt --verify downloaded
```
