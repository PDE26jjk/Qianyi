## Context

The frontend produces directed stitch pairs and a per-instance sampled grid. QYDP reads optional contiguous float32 arrays named `angles` and `compress` from each cloth mesh. The legacy sewing dictionary's `angle` entry has no effect. The seam bend builder uses the first stitch column to select the hinge edge and needs adjacent valid edges on both sides.

## Goals / Non-Goals

Support folds and gathers using existing PDNewton inputs. Preserve native editing, manual mesh rebuilds, selection semantics and script parity. Exclude plastic history editing, independent stiffness painting and changes to the solver's bending model.

## Decisions

### Author in material space

Store optional angle and shortening on the sketch edge for shared geometry. Selecting an internal segment edits that segment. Offer an explicit whole-line operation that updates all of its segments together. A seam stores a single material fold and independent A/B shortenings on the seam's ordered sides. Selecting either side shows both panel names and highlights which side will change. Selecting both halves does not apply a fold twice. Use mixed-value indication for multiple compatible targets and one undoable edit.

Use zero for flat, signed degrees in the editor and radians in storage. Define positive as folding toward the material front. Derive the engine sign from the actual incident-face order, reference normal and instance reflection. Validate positive and negative folds with a two-triangle fixture before generalizing to reversed or mirrored seams. Do not infer the sign solely from increasing vertex indices. Refuse nonzero folds on open boundaries, hole boundaries or quadratic IBM, where the required hinge or angle input is absent.

Use positive shortening in the editor and API. A 10 percent shortening maps to a factor of 0.9 and backend `compress=-0.1`. Negative shortening permits lengthening. Reject non-finite input or a factor at or below zero. The spring model applies the edge factor directly. FEM_BW averages relative changes over the three triangle edges and scales the rest metric. Show the authored adjustment separately from the measured length. Never scale a paper curve or change the needle count to implement this control.

### Compile at binding time

After pending grids are prepared, resolve each authored path on the actual pattern instance. Reuse directed sections and the existing sample map for partial spans, closed loops, internal paths and holes. Join consecutive valid sample IDs only within a continuous path. Build a vectorized lookup of unordered local vertex pairs against the exact mesh edge array sent to QYDP. Keep original orientation separately for angle signs. Derive seam hinge coverage from actual ordered pairs, validate both incident edges and exclude discontinuities, clipped samples and collapsed endpoints. Never use nearest coordinates, persistent mesh indices or the owner's sampled grid for another instance.

Collect assignments per channel with provenance. Coalesce equal contributions after orientation conversion. A nonzero contribution on an edge shared by unrelated active hinges can change them all. Reject unrepresentable combinations with panel, edge and seam references, including an unrequested internal fold on a seam host. Keep the current neutral path cheap by omitting absent arrays. Add the optional arrays to capture and check replay parity.

### Lifecycle and API

Proposed calls are `patterns.set_edge_rest`, `sewings.set_rest` and a read-only `data.mesh` field selection for resolved edge arrays. Accept stable edge and seam references. Return affected owners, stored values and any conflicts. Round-trip optional records with explicit units in the native design. Old records default to neutral. Inherit values on split, merge equal values, refuse unresolved conflicts, and propagate material intent on reflection. Surface lost targets during deletion and regeneration. Rest-only changes stop or invalidate active bindings through the existing state mechanism and protect deferred work. Require a new prepare without remeshing solely for a coefficient change.

## Risks / Trade-offs

- The single angle channel cannot express independent folds on multiple hinges sharing one edge. Diagnose this case before considering any backend extension.
- Measured equilibrium depends on stiffness and contact. Compare payload values, initial hinge state and direction of motion separately.
- Protected changes may include geometry, sewing, internal lines, pattern ownership, simulation preparation and capture. Confirm exact files before implementation.
