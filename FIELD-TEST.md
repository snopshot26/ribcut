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
