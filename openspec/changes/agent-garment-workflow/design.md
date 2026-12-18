## Context

See [the proposal](proposal.md). Polar used private access for named spline outlines, quilting, pocket rails, grouped seams, material-to-world placement, moving colliders and stitch measurements. Postmark needed repeatable sizing and remeshing. Rainbell and Drift needed moving pins. A fresh client should be able to perform those operations with the installed extension and its own mathematics.

The existing scripting contract disallows arrays everywhere. The current component library already works without Blender. The simulation bridge already prepares a single ordered input for capture and simulation. Build on those boundaries.

## Goals / Non-Goals

**Goals**

- Let a caller describe an editable garment once, validate it offline, exchange it as JSON and fit it in Blender without UI context.
- Make sampled data available as owned arrays, with explicit synchronization and recoverable errors when a draft or run changes.
- Keep the editor, generators, existing scripts and solver on the same geometry and sewing rules.

**Non-Goals**

- No general scene serialization, arbitrary triangle replacement, raw solver scene builder, direct GPU pointers, new solver or alternative stitch sampler.
- No executable component code in imported documents. Blender remains responsible for rigging, materials for rendering, cameras and saving complete projects.

## Decisions

### 1. Reuse the component library and separate authoring from exchange

| Existing evidence | Reuse | Limit |
| --- | --- | --- |
| `patternlib/spec.py` and `component.py` | `PatternSpec`, `EdgeSpec`, component defaults, labels, edge-loop checks and whole-edge `SeamSpec` declarations | A component describes one generation. A seam names one edge per slot. Auto labels such as `edge0` are positional. |
| `patternlib/curves.py` and `land.py` | Primitive conversions, cubic elevation, curve sampling and the editor edge layout | A polyline can expand into several edges. A native interpolating spline must retain its controls and remain one curve. |
| `patternlib/components/garmentcode/_common.py` and `_kernel.py` | Existing conversions for preset units, loop orientation and original edge indices | These helpers build presets. They do not parse arbitrary GarmentCode files. |
| [GarmentCode paper](https://arxiv.org/abs/2306.03642) and [connector assembly](https://github.com/maria-korosteleva/GarmentCode/blob/main/pygarment/garmentcode/connector.py) | Borrow the idea of composing ordered directed paths before resolving edge pairs | The generated [GarmentCodeData representation, supplement p. 20](https://igl.ethz.ch/projects/GarmentCodeData/GarmentCodeData-A-Dataset-of-3D-Made-to-Measure-Garments-with-Sewing-patterns-ECCV-2024-Korosteleva-et-al.pdf#page=20) carries panel outlines, placement and edge pairs. Those pairs alone cannot reconstruct the original grouping of Qianyi spans, internal rails or shared sketches. |

Use an additive `GarmentSpec` in `patternlib`. Keep existing component constructors, imports, validation and generator behavior intact. Convert their finalized results once. Reuse edge geometry and curve functions, adding explicit records for native splines and open paths. Do not pass finalized positional labels back through the explicit-label check. A component may use draft degeneracies that strict garment import must reject. Maintain source-edge to ordered landed-edge mappings so an expanded edge used in a seam covers the full run, including reversed order.

A future GarmentCode adapter can normalize declared units, transforms, winding and edge references, including fabric-side flags, against fixtures. Never equate a fabric-side flag with reversing traversal. No external package, file-format compatibility promise or model download is needed for v1.

### 2. Define one portable, resolved design

Expose `patternlib.GarmentSpec.from_component`, `from_dict`, `to_dict` and `validate` outside Blender. Use UTF-8 JSON and the same plain dictionary in `qyapi.garments.validate/import_spec/export_spec`. File helpers `load/save` use explicit caller paths. There is one semantic format. A schematic excerpt of the seam portion follows.

```json
{
  "id": "side_R",
  "a": {"pattern": "front_R", "spans": [
    {"path": "outline", "start": ["upper", 0], "end": ["upper", 1], "reverse": false},
    {"path": "outline", "start": ["lower", 0], "end": ["lower", 1], "reverse": false}
  ]},
  "b": {"pattern": "back_R", "spans": [
    {"path": "outline", "start": ["side", 1], "end": ["side", 0], "reverse": true}
  ]}
}
```

| Field | Contract |
| --- | --- |
| `format`, `version`, `units` | `qianyi.garment`, integer `1`, fixed mm for pattern geometry, m for spatial translation, radians for angles. |
| `sketches[]` | Document-local ID, CCW outline and named internal paths. Each path has vertices in mm, ordered directed edges with IDs and optional labels, a closed flag and hole intent. Edges carry endpoint references, kind, absolute controls and handle types or ordered interpolation points. Preserve sketch symmetry axis and offset. |
| `patterns[]` | ID, name, sketch ID, mirror flag, editor anchor and rotation, grain, fabric ID, granularity, layer, pressure, simulation state and scale. Optional object placement is a row-major 4 by 4 affine matrix acting on column vectors in metres. Store the effective transform once, including any mirror, without reapplying the mirror on import. |
| `fabrics[]` | ID, name, weight in g/m², thickness in mm, friction, stretch and bending triples, display colour. |
| `sewings[]` | ID, colour and two sides. A side addresses a pattern instance and ordered spans. Each span references exactly one outline or internal path ID and directed endpoints using edge IDs and normalized arc length. Closed runs may wrap. Open paths may not. |
| `provenance` | Optional generator ID, parameters and slot names for traceability. Resolved editable geometry is authoritative. Import reports that generator links are detached. |

IDs are opaque strings, scoped to the document and entity kind. Path and edge IDs are local to their parent. Names and labels remain conveniences. Preserve shared sketches and separate instance identity. Map IDs to project references on import, report any remapping explicitly and never expose mutable RNA wrappers. On export of an existing project allocate missing document IDs deterministically without modifying the scene. Compare round trips by geometry, reference graph, oriented spans and attributes modulo ID mapping and documented float tolerance. Never infer authored seams from mesh vertices.

The design file excludes sampled meshes, UV edits, pins, draped poses, avatar geometry, animation and solver history. Export lists omitted authored state. The existing `.blend` remains the complete working file. Poses have their own signature checks. Existing `scene.json` and `scene.npz` remain simulation inputs and cannot be silently imported as garments.

### 3. Stage an import before publishing it

Keep adapters separate from scene mutation. A future native `IOFormatBase` handler in `extras/io` should delegate to the same `garments.load/save` calls as an agent, using a dedicated extension to avoid claiming arbitrary JSON. The core document stays usable without the handler or a UI. Preserve optional per-entity `source` fields (`format`, `version`, `id` and `type` as strings). Never resolve live objects using foreign IDs or execute source content. Report counts requested and accepted by kind, ID mappings, conversions, omissions and errors with field paths. Unsupported required geometry fails the whole import.

Use only generated neutral fixtures for adapter checks. No Marvelous Designer or Style3D integration, sample conversion or third-party handler edits. Reserve binary companions for a later version. Require an explicit manifest binding a companion to a design digest, owner ID and ordered mesh signature before applying any such data. V1 must never discover or read loose neighbouring files.

Validate shape, finite numbers, paths, IDs, references and supported versions offline. Report checks requiring the live geometry engine separately. Use `garments.import_spec` to build a new isolated project by default, keeping the previous active project until success. Reject name conflicts unless explicit renaming is requested. Create all vertices before edges, then internal paths, then instances and fabrics, then seams. Validate the resulting set against the requested set. The existing component fallback can retain only valid siblings, which is inappropriate for strict import. On failure remove only staged resources and restore the previous active project. No dependency on Blender undo in background mode.

For edits use `patterns.create_from_spec/update_spec/create_many`, `lines`, `fabrics` and `sewings.create/create_many/replace_side/reverse`. Also expose the editor's divide, corner, fan, cut, offset, merge and existing copy modes through shared model operations. Keep a single seam matcher. `transaction` groups undo only. Checked batches preflight all members and use local restoration for a late write failure. Mark affected sampling components pending. Rebuild once on explicit request or prepare, never on a timer. Respect the existing auto-rebuild preference for ordinary editor interactions.

### 4. Separate durable references from ephemeral mappings

Return public project-scoped references for patterns, sketches, paths, edges and seams. Resolve from the scene after reload or undo. Retain name-based v1 calls and label lookup, reject ambiguity and report split, merge and deletion results. Keep a geometry revision for pending edits, reuse the ordered material mesh signature for array writes, and issue a fresh run ID per successful prepare. A signature alone cannot identify a pattern or distinguish two poses on one mesh. Include owner ID and check pending state. A stale index, even if still in range, cannot address a different object.

`qyapi.capabilities()` reports API and backend identity, supported operations and feature availability. Drive `help()` and the reference from one inventory. Keep existing message and details fields, adding stable codes, entity references, recovery hints and affected members. A remains JSON-safe. Only `qyapi.data` exposes numeric arrays. A host copy costs bandwidth but avoids dangling buffers across undo, remesh and reload.

### 5. B layer first

| Surface | Data and operations |
| --- | --- |
| `data.geometry` | Read complete paths and sample by physical arc length with source locations. |
| `data.mesh` | `status/read/read_many/scene/rebuild`, field selection, `set_vertices_many`, UV and transform writes. Material XY in mm, rest and current XYZ in m, optional normals, UV, edges, triangles, ordered boundary and world matrices. |
| `data.sewing` | Paths, sections, local needle pairs, direction and source span provenance, connected components, virtual weld map and optional observed closure. |
| `data.mapping` | Build once from material XY and triangles, apply vertex weights to XYZ, UV or continuous attributes. Return source triangles, weights, validity and distances. Use existing isolated-pin transfer rules when migrating pins. |
| `data.constraints` | Dense or sparse fixed and attachment weights, indexed targets and material-boundary selection. |
| `data.simulation` | Run table, selected fields, motion targets, controlled stepping, explicit sync. Bind against the final participation table shared with capture. |
| `data.diagnostics` | Indexed intersection pairs, stitch gaps, strain and topology findings, grouped by owner. |

Use owned contiguous float32 geometry and int32 indices, float64 transforms. Document exceptional fields. Validate finite values, units, space, shape, ranges, signature and every member before writing. Distinguish material XY from editor layout, texture UV and local/world positions. Invert world transforms once and reject singular transforms. Route rigid placement and arbitrary surface placement through the same checked writer. Do not write rest coordinates through a pose operation.

### 6. Run, assess and recover

Use the existing solver session. `sim.prepare` supplies the run ID and ordered object map. `sim.step` retains its eager writeback and substep meaning. Add opt-in `data.simulation.advance` with a deferred writeback mode, explicit sampling and `sync`. While unsynced, report the source of reads and refuse conflicting writes or implicit loss of results. Invalidate run-bound handles after an input change, undo, load or re-prepare. Use the existing equal-substep animation timing for moving targets. Interpolate vertices in the declared space and validate a fixed topology. Expose only backend fields actually supported by the loaded build.

`sim.inspect` reduces detailed arrays into named counts and maxima. Exclude topological neighbours using a declared adjacency policy and distinguish designed welds from physical closure. Check the starting layout as well as the drape. `poses.save/restore` persists named transforms and coordinates with signatures in the project. Restore is a new starting pose with no solver history. Refuse incompatible topology until the caller chooses explicit transfer. Use a separate Blender file copy for recovery across destructive design edits.

## Risks / Trade-offs

- Ambiguous paths after remeshing → keep seam definitions in material space and rebuild the sample map. Check directed endpoints and branch order.
- Large scenes → separate summaries from field-selected arrays, batch seam linking and reuse mapping weights. Measure before optimizing copies.
- Double reflection or a unit error → compare asymmetric mirrored examples at known world positions and compare actual needle pairs.
- A visually plausible result can still be wrong → record named diagnostics, sampling cadence, pin drift and a reproducible revision after reopening.
- Backend features differ across installations → feature detection, explicit unavailability and no silent fallback to private engine calls.

## Migration Plan

Ship discovery and B read access first, then guarded writes, garment exchange and fitting. Run the current client probes throughout. Keep the v1 call signatures and result types. Existing projects require no bulk conversion. New document readers reject unknown versions before mutation. A rollback can disable the new entry points and leave authored native projects usable by the existing editor. Preserve exported documents and use a compatible reader for reimport.
