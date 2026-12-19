## Why

A saved garment slid roughly 274 mm in a fresh process but moved about 2 mm in the opposite direction after another fit in the same process. Qianyi can use the improved PDNewton settings by default and overwrite the settings it owns on every managed start, while keeping obsolete engine options outside the public contract.

## What Changes

- **BREAKING** New scenes and unset fields of existing scenes use the versioned fitting defaults. Explicitly stored values, including values equal to former defaults, survive load. The new default uses two outer iterations with PCG budgets of 20 and 6.
- Publish a curated frontend parameter schema, scene and run queries, presets and an explicit scene configuration operation. Keep individual experiments temporary.
- **BREAKING** A partial preparation overlays scene settings. An empty dictionary behaves like omission. Invalid and unknown public inputs fail before mutation. Preserve the separate developer path for custom parameters.
- Send the full frontend-managed block on each managed start. Report its source and differences from the scene. Share resolution across stepping, live simulation, animation and panel application.
- Keep the existing QYDP interface. Scope isolation to managed keys and disclose the limits of external tuning.

## Capabilities

### New Capabilities

- `solver-settings` defines fitting defaults, field-level compatibility, explicit persistence and shared frontend application.

### Modified Capabilities

- `agent-simulation-control` specifies discoverable settings, overlay semantics, bound run reports and the limits of parameter isolation.

## Impact

Affects the scene solver property group, solver panel, simulation startup, capture consistency, qyapi discovery, public guides and frontend verification. Changes to protected simulation code require maintainer approval before editing. The backend, packaged binaries, garment JSON, mesh transforms, fabric setters and sewing diagnostics are outside this change.
