## Why

Designers need to shape a fold or gather without moving the paper outline. PDNewton already reads per-mesh-edge rest angles and relative length changes, but the editor has no way to assign those values to durable material paths.

## What Changes

- Add rest-shape controls to Entities for selected outline segments, internal segments and seam sides. Show the affected scope before writing.
- Author signed fold angles and positive shortening percentages. Use one angle per seam and independent length adjustments on its two sides.
- Resolve paths against each instance's current sampled grid on preparation and capture. Report overlap and representability problems instead of silently applying whichever assignment was processed last.
- Preserve settings through file reload, mesh rebuild and supported edits. Expose the same operations through qyapi.

## Capabilities

### New Capabilities

- `edge-seam-rest-shape` covers sparse authoring, directed hinges, per-side length adjustment, grid mapping, diagnostics and invalidation.

### Modified Capabilities

None. This extends selection and simulation with optional data.

## Impact

Affects the pattern editor, geometry and sewing records, instance and symmetry operations, simulation preparation, capture, native interchange and public scripts. Protected model and simulation edits require separate authorization. Uses existing QYDP inputs. No changes to CUDA, sewing topology, solver defaults or pressure.
