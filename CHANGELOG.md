# RibCut changelog

## v0.8.0

Preview a cut before exporting, protect a section of a nearby rib and repeat the same trial diameters after a STEP revision.

- **Choose a crop.** The FreeCAD macro and CLI `plan` show how much solid volume the cut keeps. Fixed width remains the default. Use `--auto-width` to retry a narrow or disconnected crop. To protect material, use [`--keep-box` with `--search-retained`](USAGE.md#keep-a-support-and-limit-volume) instead. On the [keypad tray](benchmarks/enclosures/ROUNDTRIP.md), a 21 mm cut kept the marked wall and 4.70% of the solid, down from 5.31% at 24 mm.
- **Review a changed STEP.** [`revise`](USAGE.md#repeat-trials-on-a-changed-step) compares local geometry. Even a [single match](tests/test_revise.py) can be the wrong hole. Check position against a fixed feature, opening direction and supports before confirming the face and code. Test the new series separately.
- **Export and compare.** [Resize fixes](benchmarks/resize.md) brought the adaptive run from 143 to 150 successful series on 228 inputs. [Mesh reuse](benchmarks/reuse.md) reduced the combined time for four unprotected three-trial exports. One part accounted for most of the gain and a rejected job took longer. [`gauge.py`](FIELD-TEST.md) compares coupon and plain gauge predictions against the same full parts. The sample logs are synthetic.

### Compatibility and refusals

Specify each CLI setting once except `--keep-box`. Duplicate settings now exit 2. [Geometry refusals](USAGE.md#read-a-refusal) exit 1. A cut that loses a required region or exceeds the volume cap is rejected. Protected coupons and all full parts must pass a STEP check after reopening. Inspect ordinary coupon STEP files separately. Only two of [20 enclosure selections](benchmarks/enclosures/ROUNDTRIP.md) passed all three full-part replays. A preview cannot establish export success, printability or fit.

### Upgrade from v0.7.0 or roll back

1. Keep the old installation, exact input STEP or private `source.step`, and complete trial folders. Record the FreeCAD macro location and build. Extract the new `RibCut-FreeCAD.zip` into its own directory. Point [FreeCAD](USAGE.md#freecad-desktop) at that folder and keep the macro and engine together.
2. Use fresh output folders. For an unchanged STEP, [`apply`](USAGE.md#apply-a-printed-trial) still checks the original run. A different FreeCAD build can change the mesh and stop replay. For a changed STEP, review the settings with `revise`. Start with `generate` to add new support or volume requirements.
3. To roll back, close FreeCAD, reopen it and restore the [v0.7.0](https://github.com/snopshot26/ribcut/releases/tag/v0.7.0) macro location, or run that kit's CLI. Use its original FreeCAD build, STEP and matching v0.7.0 trial folder. Keep v0.8.0 runs separate.
