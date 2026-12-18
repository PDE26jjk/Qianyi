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

## 1. Plain Python (no Blender, no engine)

The package imports without `bpy`, so these run in any interpreter that
has numpy:

```sh
python -m unittest tools.test_render_core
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
