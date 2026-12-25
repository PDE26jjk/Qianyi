# 2D strokes and measurements

The ruler in the pattern editor header toggles dimensions. The same option,
font size, decimal precision and stroke smoothing are in Qianyi preferences.
These are user settings. They do not change a garment's units, geometry,
sewing directions, mesh or simulation.

## Zoom and picking

In the Qianyi pattern editor, keep scrolling the mouse wheel near the
native view limits to enter additional zoom. The extra factor ranges from
0.2 to 16. Click the factor in the header to reset it. The transform is
local to the viewport. Lengths remain in pattern units, while picking
and snapping use screen-space distances. The extra range applies to wheel
input. A trackpad gesture can still reach the native limit.

## Reading dimensions

- Select an edge for its sampled arc length, two vertices for their straight
  distance, or a pattern for its local width and height. Edge labels use the
  same lengths as Entities. The active instance supplies the view transform.
- Multiple edges have a total at the top of the view. It includes edges that
  do not fit on screen. At most 64 selection labels are considered per view.
  Short edges yield to the total at low zoom. Overlapping labels may be hidden.
- A seam reports A and B in millimetres, signed B minus A and the B/A ratio.
  Each span contributes its unsigned travel, excluding gaps. The ratio is
  omitted when A is zero.
- Drawing shows rectangle dimensions or the current pen segment and total.
  Dragging shows the X/Y displacement and distance. Small edge drags also
  show the affected curve lengths. Rotation reports the signed principal
  angle, scaling reports the percentage and single-panel dimensions, and
  fan spread measures the gap between the two ends of the opened radius.

## Drawing and selection

Visible curves use Blender polyline coverage. The point shader derives
coverage from the pixel distance to the centre. Both the visible and ID
shaders write point size explicitly for Vulkan. The flat RGBA ID pass
uses no blending or filtering. Sewing edge endpoints have a three-pixel
fallback drawn before the edge strip so the strip wins wherever it covers.

For panels with at least 50,000 triangles, the mesh overlay caches a separate
stream of triangle corners and evaluates edge distance using derivatives of
barycentric coordinates. The XY stream costs 24 bytes per triangle before
driver overhead. It is built with the mesh batches so switching smoothing
does not require rebuilding the mesh. This threshold is a heuristic.

## Reproducing the checks

Use disposable Blender processes with this checkout enabled as Qianyi.
Run the CPU tests from the repository root. The geometry probe starts
with a blank scene. The GPU probe requires a graphics context and quits
the process. Supply a test garment explicitly for the garment runs.

```sh
python -m unittest tools.test_measurements tools.test_render_core
blender -b --python-exit-code 1 --python tools/probe_measurements.py
blender --gpu-backend opengl --python-exit-code 1 --python tools/probe_2d_strokes.py -- --backend OPENGL --dense-mm --editor 12
blender --gpu-backend vulkan --python-exit-code 1 --python tools/probe_2d_strokes.py -- --backend VULKAN --scene garment.blend --frames 16 --editor 8
```

Repeat both GPU workloads for both backends. The probe checks the active
backend, screen coverage, complete ID images and the hit area of a control
vertex. Use the separate window probe in [release checks](release-checks.md)
for logical hit tests. The window probe imports its own checkout, so run it
with factory settings.

Each timing pair is ordered off, on. STROKES measures cached visible
layers. EDITOR includes snapshot lookup, mesh overlays, plan drawing and
dynamic markers. Moving draws also transform the view and redraw the pick
plan. These are warm offscreen redraw timings including one synchronizing
pixel read per group, excluding label layout, input handling, initial
compilation, mesh construction and display presentation. Medians and p95
refer to per-draw averages from twelve groups, not individual frame times.
