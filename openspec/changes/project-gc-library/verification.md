# Project GC Library verification

The previous standalone knife-pleat fixture remains documented in [the physical probe](../../../docs/knife-pleat-probe.md). This implementation pass was limited to authoring, generated meshes, stitch pairs and optional initial coordinates. No solver run was requested for the new components. Do not infer drape quality from a valid seam graph.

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

## Remaining physical work

Tasks 4.4 and 6.4 are open for a real prepare after invalidation and the simulation regressions. The current scope intentionally excludes these runs.
