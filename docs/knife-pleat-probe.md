# Knife pleat qualification

Use [the headless probe](../tools/probe_pleated_skirt.py) in separate blank
Blender processes with a compatible Qianyi_DP build on the module path or
in QYDP_PYD_DIR. Outputs go to the specified directory. Give each trial its
own directory. This is a procedural reference fixture for GC Library.
It does not install a library or register a persistent generator.

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/probe_pleated_skirt.py -- --out run/fold --single --height 120 --strict --verify --check-every 1
blender -b --factory-startup --python-exit-code 1 --python tools/probe_pleated_skirt.py -- --out run/control --single --height 120 --strict --angle 0 --verify --check-every 1
blender -b --factory-startup --python-exit-code 1 --python tools/probe_pleated_skirt.py -- --out run/skirt24 --count 24 --strict --verify --save --check-every 1
```

Repeat the last call for 16 and 32. The strict switch changes only Planar-DAT.
Remove both `--strict` and `--verify` for a free-mode diagnostic run.
Use `--seconds 0` without verification for a sewing-only audit.
The probe writes a CSV of actual vertex pairs and millimetre positions, an
audit summary, simulation metrics and a numerical archive containing the
initial and final poses, material geometry, measured angles and seam gaps.
The optional Blender file contains the final pose. Opening that file and
pressing simulate continues from a settled pose. Run the probe to start
from the authored initial conditions. Verification requires every-step
inspection. A blocked advance records the obstruction and prior checks in
`failure.json`. The command fails to avoid treating a stopped run as a pass.

## Construction

The skirt rectangle uses one repeat of flat width L = p + 2D per pleat,
where p = waist/count and D is one turnback depth. Vertical crease paths at
f + D and f + 2D, with f = (p - D)/2, carry opposite signed targets.
Each pitch of the waistband covers two exposed spans [0, f] and
[f + 2D, L]. The two mouth vertices at f and f + 2D must share one band
vertex. No interior underfold vertex may be sewn to the band. The CSV is
checked against this independent mapping, including monotonicity, complete
coverage and duplicate pairs. Separate checks cover both vertical closures.

The default 720 mm waistband is 35 mm high. The skirt drops 600 mm. The
turnback depth is 10 mm and the grid spacing is 5 mm. Use a smaller spacing
for a shallower pleat. Fit checks reject a nonpositive face or spacing larger
than the exposed short span or half the turnback. The 24-pleat version has
a flat width of 1200 mm. Its waistband carries 145 distinct sampled stations
and 169 connections, with one shared station for each of the 24 mouths.
Sampling rounds up separately per span, so the pair count need not increase
monotonically with pleat count.

## Placement and controls

The guide placement is an explicit **pre-fold**. Its horizontal mapping
runs backwards across the return, and its radial offset has amplitude
3 mm. Across the upper 30 mm it blends into the sewn boundary. Coincident
closure points use identical coordinates, including at the cylinder wrap.
Only the band is frozen. The free panel has no body, floor, pin or supporting
collider. This trial measures retention, relaxation and correct sewing of a
pre-folded garment. It cannot establish spontaneous folding from a cylinder.
Use `--placement sine --seed 1` for the compressed cylindrical start with
a 1 mm radial perturbation or `--single --placement flat` for an unstretched
planar strip initially 5 mm below the band. Run an identical zero-target
control in each case. For a guided assembly with a real gap, use `--gap 5`
to lower the entire body by 5 mm before simulation. Verify the displacement
and gap in the resulting report. Omit `--verify` for negative controls
expected to intersect. Verification rejects intersections at checked times.
Use `--check-every 1` to include early seam motion. Checking every 25
steps misses intersections in the first ten free-mode steps. Compare
`--activation 0` to the default activation frame 10 with an initial gap.
The earlier gate is specific to this fixture and does not change application
defaults. A blocked step is a failure even if the last accepted pose was clear.

PDNewton uses FEM_BW, discrete-shell bending, 2 ms steps, three outer
iterations, bending stiffness 0.0002, velocity damping 4 per second and
target angles of opposite sign with magnitude 2.5 radians. The default
material is recorded along with the resolved parameters. Each qualification
runs 500 steps. The elapsed time covers advance calls and their sample
readbacks, excluding authoring, mesh construction and diagnostic queries.

For every crease, recover the two neighbouring triangles by their material
coordinates. Measure the signed dihedral about the increasing-height axis,
taking the median across the central ten percent of the body. A pair passes
only when both signs are correct at every sampled instant of the final tenth.
The report includes the final P95 and maximum Euclidean stitch gaps, peak
sampled gaps, support drift, body motion, edge length ratios and edge-face
intersection counts. Discrete checks do not certify the intervals between
samples. Inspect the final shape as well as the counts.
