## Context

A Sketch owns the complete boundary, handles, spline controls and internal lines. Each Pattern places that Sketch using an anchor, an angle and a mirror flag. It owns its mesh, grain and resolution. A SewingSpan addresses a particular Pattern and two edge identities with normalized positions and a walking direction. Existing mesh rebuilds may be deferred. These distinctions matter when changing the coordinates of a shared Sketch.

## Goals / Non-Goals

**Goals**

- Make one edit authoritative for both sides of one continuous pattern. Preserve all geometry needed by existing readers, even when symmetry is off.
- Make the driving side and the result predictable before commitment. Keep one native undo step and keep redraw independent of sampling.
- Keep existing references attached to the correct material whenever correspondence is known.

**Non-Goals**

- No half-only file format, arbitrary axis picker, axis defined by selecting an edge, per-element opt-outs, or permanent mirror-pair table.
- No change to G/R/S bindings, 3D simulation symmetry, triangle-by-triangle symmetry or automatic pairing of unrelated patterns. A centerline creates neither a cut nor a seam.

## Decisions

### 1. Define the axis in the editor, then store it with the full Sketch

Select an editable pattern. Offer only X (horizontal, top/bottom) and Y (vertical, left/right). Use the actual outline in editor millimetres, including curved extrema at the editor's curve tolerance. Compute the midpoint of its axis-aligned bounding box after applying placement. Do not use the anchor, area centroid, mesh samples or extended internal lines. The existing Pattern bounds include internal lines, so they cannot be used blindly.

For center (cx, cy), X maps (x, y) to (x, 2cy - y) and Y maps it to (2cx - x, y). Preview the axis and the retained side in the canvas. Ignore the position of the menu click. On activation, the user can move to either side to choose what to keep. Confirm in the canvas or cancel without a write. For an already symmetric piece, prefer reusing compatible geometry and identities.

Store enabled state, axis direction and offset in Sketch space. Freeze the axis during edits. It travels with later whole-pattern placement, including rotation, so arranging a piece cannot reshape it. Reapplying X or Y deliberately chooses a new world-aligned axis and redoes the bake. Turning symmetry off leaves the full editable result in place.

### 2. Bake the active rotation without moving the chain

Plan the rotation bake first, before computing the bounds and cutting the perimeter. Keep anchors and mirror flags. With local column vectors, let F be the active Pattern's identity or local X reflection and R its rotation. Placement is a + R F p. Write q = B p with B = F R F. Then a + F q is the old displayed point, with the active angle zero. Apply B once to vertices, absolute handles, spline controls and internal geometry, including hole contours. Transform direction vectors without translation.

For each other reader i, compensate its placement by solving R'i Fi = Ri Fi B^-1. This keeps every reader's displayed position invariant during the bake even if one member is mirrored. The subsequent change of outline is shared. Preview all affected instances, respect generator locks on the entire chain and retain each Pattern's own fabric, resolution, collision layer and seam ownership. Detach first for independent edits.

The bake changes material coordinates. Preserve physical grain and map new material points through the inverse basis before looking up previous UVs and simulated positions. Carry this basis change through deferred edits and save/reopen, composing it with pending transforms. A pure bake must not rotate the dressed garment, silently flip its face or double-transform a mirrored UV. If a required transfer cannot be represented, refuse before changing the document.

### 3. Use one directed loop and a temporary topology correspondence

Work on a detached candidate. Locate all centerline intersections before splitting. Reuse an on-axis corner, split a line or curve where needed and deduplicate shared corner hits using the existing geometric tolerance. Require exactly two distinct crossing junctions for the first version. Refuse overlap with the axis, tangencies that prevent a unique split, multiple disjoint runs or a degenerate retained half. Highlight the offending area. The two junctions remain explicit even on a straight hem.

Walk the outer contour in its stored counter-clockwise order from one junction to the other. For a retained path A -> B -> C -> D, append D -> C' -> B' -> A. A and D are shared once. Reflection reverses winding, so reverse both the order of edges and each reflected edge's traversal. Reflect and swap cubic handles and their types, reverse the reflected spline control sequence and use 1 - t for a parameter measured along a reversed edge. This is a construction rule for the whole chain. There is no independent winding choice per outer edge.

For a loop of N = 2m edges starting at A, the paired vertex of i is (-i) mod N and the paired edge is N - 1 - i. Use the ordered walk, never raw indices in the shared vertex pool. That pool also contains internal vertices. Derive the mapping for each operation from the two junctions and the pre-edit topology. A distance search could jump to a nearby dart or fold, and a persistent table would need repair after every split.

### 4. Evaluate the user's operation exactly once

Resolve the active instance, transform the original canvas pointer into its Sketch space and latch the driving side at gesture start. For toolbar or menu commands use the last valid canvas location or request a canvas pick. A single unambiguous target drives its own side. If both members of a pair are selected, only the member on the cursor side contributes. Fold independent selections from the other side onto their peers and deduplicate by identity. On the axis with no unambiguous driver, wait for a side before accepting. Never change driver midway through a drag.

Use one shared edit planner for pointer gestures, commands, redo and script writes. It evaluates the operation on the source exactly once, then reconstructs the other side from the candidate. A reflected preview uses transient geometry. Coordinate edits reuse existing objects, while topology edits reuse surviving identities using the edit's split, merge and deletion history. Rebuilding the opposite shape must not erase an unrelated seam. Selection and reference remapping use the same correspondence. Full selection in edge mode can widen or narrow a piece. Whole-pattern placement remains independent.

Constrain each junction to the axis. At a smooth junction the tangent is perpendicular to the axis. Preserve intentional corners. Reflect internal line chains and holes with their direction metadata, deduplicating geometry on the axis. Join crossing branches at the axis and keep closed holes closed. Treat an open internal chain's direction separately from outer winding. Reject ambiguous joins or unsupported topology before mutation rather than committing a half edit.

### 5. Preserve sewing intent and commit atomically

Build an old-to-new edge and parameter map before changing any collection. Reuse unchanged IDs. For a split at fraction u, map a point at t to t/u on the first child or (t-u)/(1-u) on the second, with a deterministic boundary choice. Compose with reversal when required. Remap both ends and the directed walk of each affected span on every reader. Distinguish remapping an existing seam from making a new seam on the opposite side.

On first activation the replaced half can be unrelated. Keep only proven correspondences. Show any lost spans in the preview, apply the existing lost-span and incomplete-side policy on confirmation, and never attach a reference by unrestricted nearest distance. Optional mirrored sewing is a separate explicit action using the same mapping. Require unambiguous partners on both sides, preserve order and direction, suppress duplicates and explain conflicts.

Validate the full result before writing. Apply one Sketch edit and one native undo step. Invalidate existing caches once per affected reader and follow Auto Rebuild Mesh. Sewing-only changes mark connected patterns pending. Drawing and picking must not triangulate. On undo or redo, restore geometry, axis, references and pending work together.

## Risks / Trade-offs

- Centerline passes through a concavity several times → reject unsupported contours in preview and keep the source unchanged.
- Replacing an asymmetric half loses design details → preview the replaced half and affected references explicitly.
- Editing an instance with a different rotation changes its siblings → compensate the basis before applying the shared edit and verify with a rotated mirror.
- Editing triggers new triangulation or changes material coordinates → retain material correspondence independently of current mesh density and confirm UV and drape continuity after deferred rebuilding.

## Migration Plan

Existing files default to symmetry disabled. Save ordinary full geometry and additive symmetry metadata. Disable symmetry to return to independent editing without generating any missing half. Resolve pending material transfers before opening a file with older software. No conversion of stored sewing IDs, no alternate solver input and no destructive migration are required.
