# Fitting a garment from a fresh session

Follow [Loading it](agent-api.md#loading-it) to resolve the installed extension.
Start with `qyapi.capabilities()` and `qyapi.state()`. Record the engine path,
version and supported fields. Use `help("runs")` and `help("errors")` offline.

## Interpret the drafting request first

Inspect the current project and [choose an authoring workflow](agent-api.md#choose-how-to-make-a-pattern).
For a one-off piece, create an ordinary panel. When the user points to an existing
piece, edit it in place and check its shared geometry and seams. Reserve project
components for reusable definitions or user-adjustable controls. An existing
generator can often be tuned directly. Ask before breaking links or starting
simulation. The fitting example below assumes simulation was requested.

## Reproducible example

Run from the repository root with Blender 5.2 and a compatible CUDA engine on
the interpreter path. Use a fresh output directory. This example resets only
its new background session. It never opens a user input file.

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/agent_cuff.py -- --out build/cuff-demo
```

The [script](../tools/agent_cuff.py) creates four instances, two internal
quilts and four side seams with different breaks. It wraps both layers on a
cylinder and drives a moving collider. After saving and reopening it changes
the height from 160 to 180 mm and fits again. Inspect `checks.json`,
`first.blend`, `revised.blend` and `revised.json`. Each fit samples the
initial and final state of one 24 fps interval, with a 0.8 ms solver limit.
These checks do not certify every intermediate substep or longer animations.

## Author and place

1. Use a [native design](garment-v1.md) or create individual patterns.
   Document IDs are local. Keep the ID map from import. Use `refs.describe`
   for live owners and `refs.resolve` after changes. Re-read split and
   removed edge reports before reusing a path.
2. Read `data.mesh.status`. After reopening or editing, explicitly call
   `data.mesh.rebuild()` when a mesh is pending or the boundary walk is
   unavailable. It processes the chosen project. Read operations never rebuild.
3. Ask for only the arrays needed. Geometry uses float32, local indices int32
   and matrices float64. Material XY is in millimetres. Local and world XYZ
   use metres. UV is independent of geometry. Adjacency is a pair of offset
   and neighbour arrays. No public operation exposes a borrowed GPU buffer.

```python
import numpy as np
panel = qyapi.data.mesh.read("OF", fields=["material_xy", "vertices"], space="WORLD")
xyz = panel["vertices"].copy()
xyz[:, 2] += 0.005
qyapi.data.mesh.write(panel, vertices=xyz)
```

For batches give `write_many` a list of rows containing `owner`,
`mesh_signature`, `space` and just the fields being changed. Writable fields
are `vertices`, `matrix_world`, `uv`, `fixed` and `attached`. A matrix includes
reflection already. Keep untouched snapshots for remapping. A copy with the
same vertex count can still have a different order.

For example, after changing the particle distance, build
`plan = qyapi.data.mapping.build(old, new["material_xy"])` with the original
material XY and triangle arrays. Inspect `valid` and `distance_mm`. Outside
samples fail on apply by default. Explicitly request `outside="project"` to use
the nearest boundary. Use `apply(plan, old, old["vertices"])` and reuse the plan
for UVs. Use `pins=True` for isolated constraints. Write against the new snapshot.

## Fit settings and handoff

Use `help("solver")` and the [solver configuration reference](agent-api.md#choosing-and-saving-solver-settings)
to inspect defaults and stored overrides. The cuff example uses a shorter
step than the fitting default. It writes the validated run to the scene
with `sim.configure(run_id=...)` before each save and compares the managed
configuration identifier on both reopens.

For already fitted clothing, begin with the scene settings and check the
position of a waist or shoulder landmark as well as strain and intersections.
For a first closure from separated panels, inspect intermediate samples.
In a two-square example with a 20 mm gap and a 10 mm mesh spacing,
the default fit showed transient intersections even with closed stitches.
A temporary `sim.prepare(step_h=0.00225, parameters={"pd_iters": 4})`
avoided intersections at the sampled times in three runs. This costs more
updates per simulated second and needs checking on the intended garment.
Restore the same starting pose between trials.

Record the actual backend build, configuration identifier and unverified
keys. Ensure automatic application is enabled for a managed UI handoff.
To preserve a chosen experiment, synchronize it, configure the scene by
its run ID and save the file. Reload and compare `sim.parameters()` with
the saved block before continuing. A matching managed configuration cannot
guarantee identical trajectories across runs or different engines.

## Simulate, diagnose and recover

Save a placement with `poses.save` before starting. Restore validates all panel
signatures. It restarts from geometry, without a velocity or solver checkpoint.
Save a separate Blender project copy before irreversible topology changes.
`transaction` groups undo steps only. Background sessions have no undo stack.

```python
run = qyapi.sim.prepare(step_h=0.0024)
token = run["run_id"]
dyn = qyapi.data.simulation
report = dyn.advance(token, duration_s=1/24, defer=True, sample_every=6)
positions = dyn.read(token)["vertices"]
dyn.sync(token)
print(qyapi.sim.inspect())
```

The run covers all active Blender participants. `participants` includes roles,
owner references, counts and offsets into concatenated solver data. For motion,
copy a participant row and add `vertices` in the original local vertex order
(metres). Pass rows as `targets`. Supply the complete array even for fixed pins.
Move the collider to drive attached pins. Target arrays affect the solver only.
For a persistent rig, animate the Blender object separately.

Use `substeps` or `duration_s` with `max_steps`. The system refuses an excessive
budget before advancing. `sim.step` remains eager. During deferred work the scene
is stale. Call `sync` or `discard` before authoring, saving, switching modes,
undo or loading a file. Direct Blender edits can invalidate a run. A stale run
cannot be synced. Save a known good pose and prepare again.

Call `sim.inspect` for a project summary and `data.diagnostics.inspect` for
indexed evidence. Strain is relative edge extension. Gaps and fixed drift
use mm. Attached constraints take precedence over fixed pins. Virtual welds
describe intended adjacency, independent of physical closure. Intersection
indices refer to the original triangles. Volume uses oriented virtual faces
in m³ and is absent on open meshes. Check nonmanifold counts too. Null means
unmeasured. An unsupported force, contact or closure field must never be
interpreted as a measured zero.

`strain_p99` is the 99th percentile of absolute edge strain. Also check
`worst_strain` for a local outlier, even when the percentile looks normal.
It returns the panel name, owner, mesh signature, local mesh edge and its
two local vertex indices, `rest_mm`, `length_mm` and the signed value
`strain = length_mm / rest_mm - 1`. A value of 3 means the edge has reached
four times its material length. Zero-length material edges are excluded.
`worst_gap` identifies the seam and pair producing `max_gap_mm`, with a
local vertex and mesh signature for each side. Missing measurements are
`None`. Use `sim.inspect(intersections=False)` for these checks alone after
synchronizing a pose. Read the indices against the matching mesh signature.

## Check whether the cloth followed the target

Contact protection may limit a commanded displacement. A completed step can
therefore leave a waistband away from its target. To check every output pose,
measure the endpoint of each call and record the source frame alongside it.

```python
try:
    result = dyn.advance(token, duration_s=1/30, targets=rows, measure_fixed=True)
except qyapi.QyapiError as error:
    cause = error.entity if isinstance(error.entity, dict) else {}
    if cause.get("run_id") == token and "features" in cause:
        print(frame, cause["update"], cause["reason"], cause["features"])
    raise
drift = result["fixed_drift"]
if drift["max_mm"] is not None and drift["max_mm"] > tolerance_mm:
    hit = drift["worst"]
    print(frame, hit["object"], hit["vertex"], hit["offset_mm"])
```

`fixed_vertices` counts directly fixed cloth points, including frozen panels.
The check excludes attachments and colliders. Omitted participants keep their
last command or their prepared position. The worst record identifies a
participant `index` and a zero-based `vertex` within that object.
`offset_mm` is actual minus requested in world axes. With no eligible vertices
both `max_mm` and `worst` are null. A measurement only covers the final substep.
It neither enforces a tolerance nor diagnoses the cause of the deviation.

Eager writeback reuses the final sample when one was requested. Deferred
measurement requests an endpoint read even without sampling. The latest
sample is kept privately for a later `sync` and is retired by another advance
or discard. Editing the returned sample cannot change the pending writeback.
For a deferred advance with no measurement or sampling, the position read
still waits until synchronization.

## Check fixed faces before playback

If a fully pinned waistband moves through an animated hand, no motion of the
free cloth can separate those two prescribed surfaces. Check the intended
targets before running a long take. After `run = qyapi.sim.prepare()`, use the
same participant rows and arrays as `data.simulation.advance`. For example,
`hand_xyz` and `belt_xyz` below are local-metre arrays shaped
`(frame_count, vertex_count, 3)`, one array per object.

```python
objects = {item["object"]: item for item in run["participants"]}

def poses():
    for i, (hand, belt) in enumerate(zip(hand_xyz, belt_xyz, strict=True)):
        yield first_frame + i, [
            dict(objects["Hand"], vertices=hand),
            dict(objects["Waistband"], vertices=belt),
        ]

report = qyapi.data.diagnostics.inspect_fixed_motion(run["run_id"], poses())
if report["conflict_frames"] is None:
    print("No fully fixed faces or no collider faces to check")
elif report["conflicts"]:
    print(report["first_frame"], report["conflicts"][0]["contacts"])
```

Supply strictly increasing integer frame labels. Omitted participants hold
their previous target, starting from the bound run. Object matrices are
sampled on entry. Bake rigid motion into the supplied local coordinates
when the object transform would otherwise change. Keep the scene and run
unchanged while providing samples. The call does not advance the timeline,
change the run's targets, or cache animation. Pass `first_only=True` to stop
on the first hit. In that case the counts cover only the consumed samples.

Each hit reports object names, the number of overlapping triangle pairs,
and one pair of zero-based triangle indices in the original local meshes.
The `affected_faces` dictionary maps each affected cloth object name to the
sorted union of its intersecting local triangle IDs over the checked samples.
Use the triangle array from that run's mesh, before any remesh or editing.
Only faces with all three vertices fixed count, including frozen panels.
Surface attachments, partially pinned faces, cloth self-contact, thickness
clearance and motion between samples are outside this check. An overlap
can be a touch. Inspect the indicated location before editing the motion.
Zero hits cannot certify the subsequent simulation.

## Verification scope

The reference run used Blender 5.2.2 and the local extension build identified
in [the revision check](garment-v1.md). The headless example and the separate
interactive undo probe use the source checkout. Distribution installation and
other GPU builds are separate checks. The cuff was sensitive to initial spacing,
orientation and integration step. The recorded settings are specific to this
fixture and do not establish general collision robustness.

For regression work, run `tools/probe_solver_settings.py`,
`tools/probe_agent_garment.py` and
`tools/probe_agent_api.py` in separate background factory-startup processes.
Run `tools/check_sewing_pairs.py -- --sweep` for the additional 700 grids.
Run `tools/probe_garment_undo.py` only in a disposable foreground-capable
factory-startup process because it closes its own window. Check for
`one undo restored baseline`. The ordinary editor geometry functions are
shared with the public calls. The checks cover scripted equivalence and undo,
not every modal mouse gesture.

For errors inspect `QyapiError.as_dict()` and follow `hint`. Re-resolve stale
owners before retrying. When rebuilding changes sampling, remap from a saved
snapshot instead of applying old arrays to new indices.
