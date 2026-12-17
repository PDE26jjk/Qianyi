## Context

See proposal.md for the performance problem. The current editor traverses
Blender RNA objects from `TempDrawManager.draw` and `draw_id`, and each renderer
owns Blender GPU batches, model-matrix uniforms and draw state. The current ID
path also keeps a Blender-specific framebuffer and a `pick_of_id` table on a
global manager.

The new design deliberately changes the overlap order. The order is therefore
part of the new render plan rather than an attempt to reproduce the old
per-object order. Correctness is defined by the logical element represented by
each layer and by the deterministic priority of those layers.

## Goals / Non-Goals

**Goals:**

- Keep geometry preparation and pick semantics independent of Blender.
- Make pan and zoom camera changes cheap without rebuilding geometry arrays.
- Produce visible and ID plans from the same logical layers and the same stable
  pick entries.
- Group draw work by primitive and GPU state, with contiguous arrays and one
  batch per compatible layer.
- Make the Blender frontend one adapter that can later be replaced by a
  browser, WebGPU, WebGL, or another native frontend.
- Keep a migration switch while the new path is validated.

**Non-Goals:**

- Moving pattern editing commands, the simulation bridge or the model schema
  out of Blender in this change.
- Reproducing the old overlap order. When elements overlap, the new canonical
  layer priority decides which visible color and pick target wins.
- Replacing the pattern mesh and silhouette implementations in the first pass.
- Implementing a browser frontend. The neutral plan is the integration
  contract that makes one possible later.
- Moving hover, tool and moving-curve previews into the batch cache. They keep
  their small dynamic overlay path, but the adapter boundary must remain clear.

## Decisions

### 1. A neutral snapshot is the only input to the batch builder

The pure package accepts a `DocumentSnapshot` made of plain values and arrays.
It contains the document identity and revision, patterns and their numeric
2D affine transforms, outline and internal-line geometry, sewing geometry,
selection, display settings, edit mode and sub-mode. Geometry entries carry
stable logical UUIDs and element kinds. No entry carries an RNA pointer or a
Blender object.

The Blender source adapter reads the existing model and produces this snapshot.
The adapter owns RNA lookups, `need_render_update`, geometry preparation and
model-specific invalidation. The builder never calls `calc_matrix`, accesses a
property group or reads `global_data`.

The snapshot boundary uses contiguous float32 and integer arrays where the
Blender backend needs them. It also has a list/typed-array equivalent so a
future frontend can serialize the same plan without importing NumPy.

### 2. Python/NumPy is the canonical backend

The first implementation is pure Python with NumPy vector operations. It must
run without QYDP, a native extension or a CUDA runtime. The backend boundary is
an explicit operation such as `build_plan(snapshot, dirty_slices) -> RenderPlan`,
and the result is defined entirely by the neutral protocol.

An optional native C++ CPU backend may implement the same operation after
profiling shows that snapshot-to-plan construction is the dominant cost. It may
be exposed through pybind11 for Blender or another host binding, but it must
accept host arrays and return the same serializable plan records. It must not
accept RNA objects, Blender GPU resources or Python renderer instances.

The NumPy backend remains the reference implementation. A native backend is
adopted only when it passes an output-equivalence probe and clears the measured
rebuild budget. Keeping the interface at the plan boundary also leaves the
algorithm portable to a browser worker or a future WebAssembly backend.

### 3. RenderPlan and PickPlan share one canonical layer order

The builder returns immutable plan records. Each record contains a primitive,
positions, optional indices, color data, line width or point size, blend mode,
an explicit order, and the source revision. ID records carry a logical pick
entry instead of a display color. The Blender adapter encodes that entry into
RGBA8 only at draw time.

The visible layer priority is:

1. normal outlines and internal lines
2. invalid markers, symmetry axes and grain guides
3. selected outlines and selected edges
4. normal vertices and spline points
5. selected handles and selected vertices
6. sewing sides and selected sewing connectors
7. sewing snap points

The ID plan uses mode-specific layers with the same deterministic priority.
Pattern mode retains its mesh-fill pick layer. Edge mode retains member-specific
edge IDs, non-vector handle filtering and point-over-line priority. Sewing mode
retains side-specific IDs, pointed-end IDs and the `ADD_SEWING1` sub-mode. The
plan builder records these semantics without depending on the framebuffer.

This grouping intentionally changes which element wins at an overlap. The
layer priority is stable, documented and shared by visible rendering and ID
rendering, so a frontend cannot show one priority while picking another.

### 4. Pattern transforms are baked before the frontend camera

The builder applies each pattern's numeric affine transform to its geometry and
stores the result in editor coordinates. The frontend applies only its camera
projection for pan and zoom. A camera change therefore reuses the plan and
rebuilds only the framebuffer-specific ID target when needed.

The plan does not store Blender matrices. A small affine representation is
enough for the current two-dimensional editor and maps directly to JavaScript,
WebGPU and WebGL data types.

### 5. Cache by document, geometry revision and display state

The source adapter exposes monotonic revisions for document structure, each
pattern's geometry, transforms, sewing geometry and selection/display state.
The builder keeps one slice per pattern and layer, keyed by the document
identity and those revisions. A geometry edit rebuilds affected slices. A
selection or display change rebuilds only affected visual layers. A pan or zoom
does not rebuild slices.

The boolean `need_render_update` remains an input to the Blender source adapter
until a revision is available, but it is not the batch cache key. File load,
undo, addon reload and a changed node tree invalidate the document cache.

GPU batches are owned by the Blender adapter and keyed by the plan revision,
layer signature and GPU context. The ID texture, pick table and current region
are keyed per editor region. A global singleton may coordinate drawing, but it
must not share a region-specific pick result with another Node Editor.

### 6. Blender is an adapter, not the render model

The Blender adapter creates one position/color shader for compatible line and
point layers. The shader receives the frontend camera projection and per-vertex
color. ID colors use a flat varying, no blending and the existing exact
RGBA8 encoding. The adapter restores line width, point size, blend and depth
state after each layer group.

`TempDrawManager` coordinates the source adapter, plan cache, Blender adapter,
dynamic overlays and the existing mesh/silhouette paths. `PatternRenderer`,
`CurveRenderer`, `PointsRenderer` and `SewingRenderer` may remain for dynamic
previews during the migration, but the cached editor geometry is no longer
drawn through their per-object methods.

### 7. Picking is a frontend-neutral result

The plan owns a logical `PickEntry` containing document identity, pattern UUID,
element kind and element UUID. The Blender adapter maps the entry to a temporary
RGBA8 ID and reads it back from its region's framebuffer. A browser adapter can
use the same entries with a WebGL/WebGPU ID pass or a CPU spatial index. The
core API returns the logical entry, so selection operators do not decode Blender
colors themselves.

### 8. GPU creation and lifecycle stay in an interactive adapter

The project explicitly has no usable GPU drawing context in background Blender.
Shader and offscreen tests therefore run in a visible Blender window or another
frontend context that supplies a GPU context. Pure plan tests run outside
Blender. Unregister, file load, undo and addon reload discard context-bound GPU
objects and document-bound pick tables.

## Risks / Trade-offs

- **Overlap behavior changes** → the canonical layer priority is explicit, and
  synthetic overlap fixtures verify that visible and ID plans agree.
- **A stale slice draws or picks the wrong element** → source revisions cover
  structure, geometry, transforms, selection, display, mode and sewing state;
  debug mode rebuilds all slices and compares them with cached output.
- **The source adapter or NumPy builder remains CPU-heavy** → profile snapshot
  extraction and plan construction separately from GPU draw time, then optimize
  the dominant stage with NumPy or revision-level caching. If the NumPy path
  still misses the rebuild budget, use the optional native backend contract.
- **GPU batches retain old context resources** → adapter caches include context
  identity and are cleared on load, unregister, reload and region changes.
- **Large projects use more memory** → measure CPU and GPU peak memory, keep
  slices compact, and avoid caching plans for inactive documents.
- **The neutral protocol grows Blender-specific fields** → review every field
  against plain serialization. Blender pointers, RNA paths and GPU objects are
  forbidden in the protocol.
- **Mesh fill and dynamic overlays remain separate** → expose them as explicit
  adapter layers so later frontends can add them without coupling the core
  builder to Blender.

## Migration Plan

1. Define the neutral snapshot, render-plan and pick-entry protocol with pure
   fixtures and no Blender import.
2. Implement the pure builder and its deterministic grouped layer order.
3. Implement the Blender source and GPU adapters behind a migration switch.
4. Run the new visible path while the old ID path remains available, then run
   the new ID path after logical pick and framebuffer tests pass.
5. Validate Pattern, Edge and Sewing modes, including all relevant sub-modes,
   with pan, zoom, selection, drag, undo, reload and addon reload.
6. Measure snapshot, plan-build, GPU-upload and draw costs independently on
   both reference scenes and dense synthetic fixtures.
7. If the NumPy builder misses the measured rebuild budget, implement the
   optional native C++ backend, compare its plan bytes and timings, and keep
   NumPy as the reference path.
8. Leave the switch available for one user session. Remove the old path only
   after the session and the automated checks pass.

## Open Questions

There are no unresolved architectural questions for this change. The neutral
protocol, grouped overlap policy, frontend boundary and migration sequence are
fixed for review.
