# Project GC Library verification

The previous standalone knife-pleat fixture remains documented in [the physical probe](../../../docs/knife-pleat-probe.md). The initial implementation pass was limited to authoring, generated meshes, stitch pairs and optional initial coordinates. No solver run was requested for the new components. Do not infer drape quality from a valid seam graph.

## Checks

- The pure library suite ran 27 tests. The garment conversion suite ran four tests. The portable skirt retains fold targets, resolution and directed runs.
- The background project probe built a 720 mm waist, 600 mm drop, 10 mm turnback skirt at 5 mm spacing. The 16, 24, 32, 16 sweep retained the original panel IDs and references to surviving edges, crease paths and seams. It yielded 177, 169, 225, 177 waistband pairs respectively. The maximum material-space error was below 0.0001 mm. Both sides of each mouth shared a band station. Side seams and waist stitches coincided after optional placement. Mirrored and original material fold targets had the same distribution.
- The probe also exercised two roots with colliding IDs, an installed name collision, a helper edit of unchanged byte length, unavailable sources, explicit trust, relocation, Save As, Save Copy, reopen, rollback after writing the second instance, pending meshes, stale plans, schema rejection and removal of a generated seam. An injected unsynced state and stepping state refused updates. This is not an end-to-end live simulation check.
- The separate UI probe exercised the operator and API on two linked generators. One undo and redo restored both revisions without executing a sentinel or changing the file. The probe also checked dynamic shirt panels, cached and broken thumbnails, and the draw branches for narrow and wide regions using a test layout.
- The built-in probe built all 26 components with defaults and exercised 16 variations. It checked directed seam endpoints, resolved neck arcs, skirt seams, open slits, dart leg correspondence and panel-count changes. The 42 checks do not cover every permitted parameter combination.

## Update cost

Three explicit publications per case against an already created scene. Each revision changed a source comment to force a full rebuild with identical sizing. All instances were 24-pleat skirts at 5 mm spacing, automatic rebuild enabled. Timing covers the reload call including its validation and mesh updates, excluding the separate preview. Process working set sampled about every 8 ms includes Blender, Python and driver allocations on the host. It does not measure device memory or isolated component memory.

| Linked skirts | Reload seconds | Median seconds | Largest sampled process RSS (MiB) |
| --- | --- | --- | --- |
| 1 | 0.823, 0.669, 0.736 | 0.736 | 383.85 |
| 2 | 1.360, 1.270, 1.442 | 1.360 | 416.37 |

These timings are indicative. They precede the final installed-component fixes. Interactive parameter changes can block while remeshing. Direct numeric entry or deferred mesh updates are preferable for dense garments.

## Solver lifecycle and release checks

The follow-up probe in `tools/probe_library_simulation.py` uses two small sewn panels,
one generated and one authored separately. It runs with a blank background
session. For an installed extension set `QY_TEST_EXTENSION=1` and use the
enabled user-default extension instead of the source import.

- The engine advanced one deferred step. Publishing a changed component failed
  until the pending data was synchronized. A running live session also rejected
  the publication. Neither refusal consumed the plan.
- With automatic rebuilding off, publishing after a new prepare and step
  invalidated the session and marked both meshes pending. Stepping without
  preparation failed. A fresh prepare rebuilt both meshes, rejected the old run
  ID and advanced two steps with finite positions and seven valid stitch pairs.
  The regenerated panel height changed from 200 to 170 mm.
- Both the source and installed extension passed the lifecycle probe. The
  project library sweep, built-in seam catalog, sewing pair suite, agent API,
  garment, solver settings, rest shape, physical fabric, and UI undo checks
  passed. The project change passed strict OpenSpec validation.

This tests invalidation and rebinding. It does not certify arbitrary garment
drapes, motion sequences or equipment configurations.
