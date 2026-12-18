## Why

The Polar coat can be authored and draped today, but its scripts use private project, mesh, stitch and solver objects. An agent needs to reproduce and revise that work from a fresh Blender session using a discoverable public API, with a portable description of the editable design.

## What Changes

- Use the garment document as a common interchange boundary. Record optional source identities, return import loss reports and design a native adapter for the existing IO registry.

- Keep existing high-level `qyapi` calls and JSON results (A). Add explicit array operations under `qyapi.data` (B) for placement, sampling, pins, motion and inspection.
- Introduce `GarmentSpec` v1 in the Blender-free `patternlib` package. Use the same data in memory and on disk. Adapt the existing component output, including its whole-edge seams, and retain ordered multi-span and internal paths in the native format.
- Add checked batch authoring, explicit mesh synchronization, stable references, effective simulation inputs, pose recovery and compact diagnostics. Document the public workflow from an empty file through a second fitting after an edit.
- Demonstrate that a fresh agent can do the garment work without importing private add-on modules or calling the engine directly. Keep Blender scene work available through `bpy`.

## Capabilities

### New Capabilities

- `garment-interchange` — versioned, validated editable garments and component conversion.
- `agent-array-access` — typed mesh, mapping, sewing and constraint data with guarded batch writes.
- `agent-fitting-workflow` — placement, recovery, diagnostics and a public-only acceptance workflow.

### Modified Capabilities

- `agent-scripting-surface` — scope the plain-data guarantee to A, permit owned NumPy arrays in B and extend discovery and errors.
- `agent-pattern-authoring` — author named curves, internal paths and fabrics in batches and expose remapping.
- `agent-sewing-control` — create and edit both directed sides as ordered spans while retaining existing edge calls.
- `agent-simulation-control` — provide run identity, dynamic inputs, bounded stepping and explicit synchronization.

## Impact

Touches `patternlib`, `qyapi`, the existing model and simulation bridge, public documentation and verification assets. Keep the existing sampler, seam pairing, solver, extension packaging and dependency budget. No changes to the engine repository are required.

## Non-goals

No Marvelous Designer or Style3D readers, writers, sample dependencies or changes to independently maintained format handlers. Binary companion files are a future extension.

No raw physics scene API, arbitrary mesh replacement, new solver, MCP service or UI redesign. General GarmentCode file conversion, live generator round-tripping and exact solver checkpointing are deferred.
