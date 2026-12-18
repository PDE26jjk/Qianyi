## Why

The pattern editor spends about 88 ms per redraw while the view moves in edge
mode on a 64-pattern project, and 109 ms for the whole window frame that
contains it. The cost comes mostly from per-object GPU work and from the
editor being tied directly to Blender's renderer. This prevents the editor
from scaling with large projects and makes a future browser or alternate
frontend expensive to build.

## What Changes

- Add a frontend-neutral render-plan and pick-plan layer. It contains plain
  geometry arrays, transforms, render state, layer order and logical pick
  entries, with no `bpy`, `gpu`, `mathutils` or Blender RNA objects.
- Add a pure Python/NumPy batch builder that converts a project snapshot into
  contiguous visible and ID layers. Pattern transforms are applied in editor
  coordinates. Pan and zoom remain frontend camera operations and do not
  rebuild geometry.
- Define the builder as a backend-neutral interface. Python/NumPy is the
  required implementation. An optional native C++ CPU backend may implement
  the same interface later, without making QYDP or a compiled extension a
  dependency.
- Use a deterministic state-grouped layer order. Overlapping elements are
  intentionally resolved by this new order, so the old per-object overlap
  order is not a compatibility requirement.
- Add a Blender adapter that converts the neutral plan into GPU batches and
  handles the Blender camera, framebuffer, shader and resource lifecycle.
- Keep the pick table in the neutral plan. Blender may use an ID framebuffer,
  while another frontend may use the same logical targets with its own GPU or
  CPU hit testing.
- Batch flat pattern mesh fills through the same neutral plan. Keep silhouette,
  stress/debug mesh coloring, tool previews and hover previews behind explicit
  adapter boundaries during the first pass.
- Keep the old Blender path behind a migration switch until the new path has
  passed the interaction and performance checks.

## Capabilities

### New Capabilities

<!-- This is a rendering refactor. No standalone user-facing capability is
     introduced, so no new spec delta is required. -->

### Modified Capabilities

<!-- No existing requirement changes. The overlap order is deliberately left
     outside the compatibility contract and is defined by the new renderer. -->

## Impact

- New frontend-neutral render-plan, snapshot and pick-map modules under the
  Qianyi package.
- `Qianyi/gizmos/temp_draw_manager.py` becomes a coordinator instead of the
  owner of Blender-specific geometry construction.
- `Qianyi/gizmos/base_renderer.py` and the editor renderers gain the Blender
  adapter and the position/color shader used by visible and ID layers.
- The Blender adapter must integrate with `draw_editor.py`, selection and
  preselection without placing Blender objects in the neutral plan.
- `global_data.py` and `registration.py` need cache and GPU-context lifecycle
  handling for file load, addon reload, undo and multiple editor regions.
- The first implementation depends only on Python and the NumPy bundled with
  Blender.
- A future native C++ backend is optional and must consume and return the same
  neutral snapshot and plan data. No QYDP change is required for this change.
- `Qianyi/model/sewing.py` is a protected model file, and it did change: a
  seam carries a monotonic `render_revision`, and `update()` returns the two
  side polylines it built. `model_data.py` and `global_data.py` gained the
  parent-place table and the identity checks the editor's redraw reads.
- Verification covers both the pure builder and the Blender adapter on
  `Polar_Patterns.blend`, `Tideglass_Qianyi.blend`, and synthetic overlap and
  topology fixtures.
