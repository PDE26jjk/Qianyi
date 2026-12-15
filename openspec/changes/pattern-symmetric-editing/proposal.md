## Why

A designer shaping a single bodice currently has to repeat edits across its center or maintain two separate panels. A symmetric pattern should let the designer work from either side while keeping one editable outline, one continuous cloth mesh per pattern, and reliable sewing references.

## What Changes

- Add two choices in the 2D pattern editor. X is a horizontal axis through the displayed outline center and Y is a vertical axis through that center. Apply the active pattern's rotation to its geometry before reflecting and reset its rotation to zero.
- Preview which half will survive under the canvas cursor. Keep a complete Sketch and rebuild the opposite half from one edit. Preserve the existing point, edge and G gestures, including when the selection spans both halves.
- Keep one counter-clockwise perimeter and shared center vertices. Support curves, internal lines, holes and topology edits without a permanent element-pair table.
- Preserve references to surviving geometry. Preview affected sewings before replacing a half. Keep the optional creation of reflected sewing spans separate from geometry synchronization.
- Respect shared Sketch instances, generator locks, native undo and manual mesh rebuilding. Disabling symmetry leaves the complete geometry independently editable across its two halves.

## Capabilities

### New Capabilities

- `pattern-symmetric-editing` defines activation, single-sided edits, geometry reconstruction, reference continuity and persistence.

### Modified Capabilities

- `agent-pattern-authoring` extends the existing point-edit contract to keep an enabled symmetric Sketch consistent when edited through the script surface.

## Impact

Affects the Blender add-on's Sketch and Pattern models, edit operators, preview and picking, sewing remapping, mesh transfer, and existing scripting calls. Coordinates with the active `sketch-and-pattern-layers` and `pattern-editing-toolkit` changes. No new engine input format, CUDA solver, or runtime dependency is needed.
