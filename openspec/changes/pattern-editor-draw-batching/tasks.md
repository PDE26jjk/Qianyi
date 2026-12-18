## 1. Neutral render protocol

- [x] 1.1 Define `DocumentSnapshot`, affine transforms, `RenderLayer`,
  `RenderPlan` and `PickEntry` without importing `bpy`, `gpu`, `mathutils` or
  Blender RNA, and verify the package imports in plain Python.
- [x] 1.2 Define the canonical visible and ID layer priority, including Pattern,
  Edge, Sewing and `ADD_SEWING1` semantics, and verify the order with synthetic
  overlap fixtures.
- [x] 1.3 Define a serializable array representation for positions, indices,
  colors and pick entries, and verify a JSON or typed-array round trip preserves
  geometry and logical IDs.

## 2. Pure plan builder

- [x] 2.1 Build outline and internal-line layers from one snapshot with numeric
  transforms already applied, and verify open chains, closed chains, empty
  chains and degenerate edges do not connect unrelated geometry.
- [x] 2.2 Build vertex, spline-point, handle, sewing-side and sewing-point
  layers with their state, size and color data, and verify each layer has the
  documented primitive and draw priority.
- [x] 2.3 Build flat pattern mesh-fill layers with per-pattern colors and
  triangle indices, and verify MESH mode excludes fills while SOLID mode uses
  one grouped fill layer.
- [x] 2.4 Build the ID layers and logical pick table from the same source walk,
  and verify member-specific edge IDs, vector-handle filtering, point priority,
  sewing-side IDs and pointed sewing ends.
- [x] 2.5 Add a debug rebuild-everything mode and verify cached and full plans
  are byte-equivalent for the same snapshot.
- [x] 2.6 Define the backend-neutral `build_plan` interface, make Python/NumPy
  the default implementation, and verify the builder runs without QYDP or any
  native extension.

## 3. Snapshot and cache invalidation

- [x] 3.1 Implement the Blender source adapter that converts the existing model
  into a neutral snapshot, and verify no Blender object or RNA path appears in
  the resulting plan.
- [x] 3.2 Track document, pattern geometry, topology, transform, selection,
  display, mode, sub-mode and sewing revisions, and verify each change rebuilds
  only the affected slices. Transform-only drags use a static plan plus a
  dynamic moved-pattern plan, with ID publication deferred until stable.
  Verified by the maintainer on 2026-12-18: the transform split, and the
  release of the deferred ID pass on cancel, tool switch and focus loss.
- [x] 3.3 Verify pan and zoom reuse the plan, while file load, undo, addon reload,
  node-tree changes and region changes invalidate document or GPU caches as
  appropriate.
  Verified by the maintainer on 2026-12-18, including two node-editor areas
  open on one project.
- [ ] 3.4 Measure plan-build time, CPU memory and peak GPU memory on a dense
  synthetic fixture and record the result before adding further layers.

## 4. Blender rendering adapter

- [x] 4.1 Implement the position/color shader and GPU layer adapter in a visible
  Blender window, and verify shader creation and an offscreen draw without using
  background Blender GPU APIs.
- [x] 4.2 Convert line and point layers into GPU batches with one camera
  projection, flat ID colors, exact RGBA8 encoding and restored GPU state, and
  verify the adapter handles region resize and context recreation.
- [x] 4.3 Integrate the visible grouped layers into `TempDrawManager` while
  retaining mesh fill, silhouette and dynamic overlay paths, and verify Pattern,
  Edge and Sewing mode screenshots on both reference scenes.
- [x] 4.4 Integrate the ID layers per mode and sub-mode, and verify a click,
  hover and box selection resolve the same logical entry as the plan after
  pan, zoom and region resize.
  Verified by the maintainer on 2026-12-18, in every mode and sub-mode.

## 5. Frontend boundary and migration

- [x] 5.1 Keep Blender selection operators consuming logical pick entries rather
  than decoding GPU colors, and verify selection still updates the existing RNA
  objects in all three edit modes.
- [x] 5.2 Add a migration switch for the old and new renderer paths, and verify
  switching does not retain batches, pick tables or ID textures from the other
  path.
- [x] 5.3 Add a pure frontend-adapter contract probe that consumes the same plan
  with a minimal non-Blender sink, and verify the sink receives only neutral
  values and stable logical IDs.

## 6. Regression and performance verification

- [x] 6.1 Compare the new and old paths on non-overlapping geometry for visible
  colors, line topology and logical picks. Verify overlapping geometry follows
  the documented new layer priority instead of requiring legacy order.
- [x] 6.2 Run interaction regressions for single click, box selection, hover,
  vertex drag, control-handle drag, sewing-side pick, sewing-end pick and
  `ADD_SEWING1` on synthetic and reference scenes.
  Verified by the maintainer on 2026-12-18, with a real mouse.
- [x] 6.3 Run lifecycle regressions after undo, redo, file load, addon reload,
  mode switches, view changes and area resize. Verify no stale ID image or
  logical pick table remains.
  Verified by the maintainer on 2026-12-18.
- [x] 6.4 Measure snapshot extraction, plan construction, GPU upload, visible
  draw and ID draw separately in Pattern, Edge and Sewing modes on both
  reference scenes. Record the result against the 56 ms baseline.
- [x] 6.5 Apply the performance gate to the NumPy backend. Verify the measured
  rebuild budget, or record the profile that justifies a native backend.
- [x] 6.6 The NumPy backend meets the measured rebuild gate, so no native C++
  backend is required. Keep the optional backend contract documented for a
  future profile that proves otherwise.
- [ ] 6.7 Keep the old path available through one user session, then remove it
  only after the automated probes and manual interaction checks pass.
