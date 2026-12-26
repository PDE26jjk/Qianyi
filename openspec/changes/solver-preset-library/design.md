## Context

SolverParams is a per-scene RNA group. Typed fields may be absent, shadowed by older custom entries, or specific to a comparison solver. Alpha 3 stores solver settings in the blend file.

## Goals / Non-Goals

**Goals:** Explicit actions, reliable recovery across save/reopen and offline JSON transfer.

**Non-Goals:** Replacing material libraries, exporting physics state, changing the CUDA binary or picking a step automatically.

## Decisions

- Use a menu and named operators, not a dynamic enum. Store user presets per scene and keep the current label separate from the values. Derive Custom by comparing current settings against the selected snapshot.
- Store solver, numerical controls, custom entries, application policy and wind binding. Local snapshots retain Blender object identity. Portable files refer to a scene wind object by name and require a compatible target.
- Default resets managed controls. Fast Fitting is the original fitting_v1 overlay. Accurate applies a smaller step and larger iteration budgets. Polar uses the recorded Alpha 3 setup. Preserve independent controls on overlays and make scope visible.
- Restore exchanges current and previous snapshots, including unset field storage. Validate changes through the existing resolver, reject live or unsynchronized writes and discard prepared data only on successful changes. Legacy flat imports retain patch semantics.

## Risks / Trade-offs

A single restore point keeps scene storage bounded. Save a named preset for long-term recall. A missing external object or unsupported engine must surface a diagnostic. No upgraded defaults run during load.
