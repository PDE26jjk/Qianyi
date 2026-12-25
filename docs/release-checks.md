# What to run before a release

The checks below are the ones that have to pass before the add-on ships. They
are grouped by what they need: plain Python, background Blender, or a visible
Blender window with a real GPU.

No probe opens a maintainer `.blend` by default. A probe that needs a
saved scene takes `--scene` and says so in its usage line, and
`tools/make_probe_scene.py --out <file>` builds the fixture the
scene-file probes were written against.

The maintainer's own instruments - the renderer switch, the status-bar frame
time and the console level - are described in
[environment-switches.md](environment-switches.md).

## Alpha 3 compatibility and examples

The Windows x64 test archive pairs the **0.1.0-alpha.3** add-on with the
unchanged **0.1.0a2** engine for Blender's CPython 3.13. The runtime check
covered Blender 5.2.2 LTS. Source review alone does not qualify another
Blender binary.

1. Install the inner extension ZIP using a clean profile. Check the engine
   path and version, close Blender and reopen without a development launcher.
   The supplied examples use PDNewton and gDel2D. They need no NeDO weights.
2. Inspect **Preferences → Add-ons → Qianyi**. A fresh install runs one
   isolated background Blender worker against a generated empty library and
   a test mesh. Only a compatible SDNA layout and matching sparse memberships
   enable accelerated reads. A changed build, damaged receipt or failed probe
   uses the standard reader. Use **Verify Vertex Group Acceleration** to retry.
   Restarting with a matching result must leave the receipt unchanged.
3. Check `01_Cuff` by pulling the lower edge. Check pressure on `02_Drift`
   and the pinned canopy in `03_Rainbell`. Record the first seven frames
   of `04_Rainbell_Motion` and check playback and resume separately. Inspect
   the jacket seams on `05_Polar`. Run simulations on disposable copies.
4. For `06_Skirt24`, review and trust only the supplied Components directory.
   Set 16, 32 and 24 pleats in turn. Inspect the waistband seam and both
   side closures before applying **Initial 3D layout**. The sample has no
   waist support. Placement alone does not imply a fitted simulation.
5. On a new Blender build, compare a fixed workload against the previous
   package and against the RNA reader. Report median, P95, mesh sizes,
   triangulation fallbacks and the pin-read phase. Investigate a complete
   rebuild regression above 10% before accepting an optimization change.

## 1. Plain Python (no Blender, no engine)

The package imports without `bpy`, so these run in any interpreter that
has numpy:

```sh
python -m unittest tools.test_render_core tools.test_animation_cache
PYTHONPATH=. python tools/probe_frontend_contract.py
python Qianyi/patternlib/tests/run_tests.py
```

| Check | What it proves |
| --- | --- |
| `tools/test_render_core.py` | The neutral protocol, the plan builder, the id encoding and the serialization round trip. |
| `tools/probe_frontend_contract.py` | A non-Blender sink consumes a plan and receives only neutral values and stable logical ids. |
| `Qianyi/patternlib/tests/run_tests.py` | The pattern library components. |

## 2. Background Blender (no GPU context)

```sh
blender.exe -b --factory-startup --python tools/probe_plan_layers.py -- --scene <file.blend>
blender.exe -b --factory-startup --python tools/probe_plan_timing.py -- --scene <file.blend>
```

| Check | What it proves |
| --- | --- |
| `tools/probe_plan_layers.py` | The layers the builder asks for in each mode, before any pixel is drawn. |
| `tools/probe_plan_timing.py` | Snapshot extraction, plan construction and batch creation per mode. |

### Mesh, pin and cache checks

Run from the source root with the corresponding engine on Blender's Python
path. Use a disposable Blender profile for the verification tests. Background
mode removes the viewport requirement. Meshing and simulation still need CUDA.

```sh
blender -b --factory-startup --python-exit-code 1 -P tools/probe_pin_validation.py
blender -b --factory-startup --python-exit-code 1 -P tools/probe_pin_groups.py
blender -b --factory-startup --python-exit-code 1 -P tools/probe_pattern_uv.py
blender -b --factory-startup --python-exit-code 1 -P tools/probe_animation_cache.py
blender -b --factory-startup --python-exit-code 1 -P tools/check_sewing_pairs.py
```

Append `-- --bench-rebuild` to the pin group probe for an interleaved
1 mm comparison with empty, sparse and dense groups. The benchmark requires
a verified fast path. Compare weights exactly after painting and removing
groups. Check [animation cache continuity](animation-cache.md#reproduction)
and [measurement and picking behavior](2d-strokes-and-measurements.md) separately.

## 3. A visible window (real GPU)

A frame has to come from the window's own redraw: outside the draw callback the
projection is whatever the context happens to hold, so a frame captured from a
script shows the editor somewhere it is not.

```sh
blender.exe --factory-startup -p 20 20 1860 1080 \
    --python tools/probe_editor_parity.py -- --scene <file.blend> --out <dir>
```

| Check | What it proves |
| --- | --- |
| `tools/probe_editor_parity.py` | The editor's own frames on both render paths. |
| `tools/probe_compare_draw_paths.py` | Legacy and batched redraws of one session: timings, a screenshot of each, and the two logical pick tables. |
| `tools/probe_batched_pick.py` | A real screen-coordinate pick in edge, pattern and sewing mode, in every display mode, plus a box selection and the seam ends. |
| `tools/probe_batched_lifecycle.py` | The document and GPU plan caches reset on clear, file load and add-on reload. |
| `tools/probe_pan_frames.py` | Whole-frame time while the view moves, against the same window without the editor's draw callback. |
| `tools/probe_first_frames.py` | The first frame of a session and the first frame of each mode. |
| `tools/probe_sewing_select.py` | The frames after selecting seams one after another. |
| `tools/probe_undo_frame.py` | The frame after one undo, on both paths. |
| `tools/probe_box_select_all.py` | A box over the whole region after a mode switch and an undo. |
| `tools/probe_delete_hover.py` | Deleting the seam the pointer is over, then redrawing. |
| `tools/probe_add_vertex.py` | The real add-vertex operator on a sewn spline edge: both curves and the seam's stretch survive. |

## 4. By hand

The probes drive the editor through its own callbacks; these need a person with
a mouse:

- Hover highlight, vertex drag and control-handle drag in the pattern editor.
- `ADD_SEWING1`: the first edge picked after the tool takes the sub-mode.
- Two node-editor areas open on the same project.
- Dragging a pattern that has a seam to a pattern that stays.
- With Chinese on (Preferences > Interface > Language), a panel of the add-on:
  its text is Chinese, and the strings Blender's own dictionary already
  translates keep Blender's wording (see `Qianyi/m17n.py`).

## 5. The specification

```sh
openspec validate --all
```
