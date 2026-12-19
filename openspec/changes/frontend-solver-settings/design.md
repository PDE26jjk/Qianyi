## Context

The scene already owns typed solver properties, a custom list, an application toggle and JSON import. The current preparation path can submit only caller-supplied fields. QYDP keeps a process-wide numeric map and updates individual keys. A file reload alone cannot isolate experiments. See [the proposal](proposal.md) and [fitting defaults](specs/solver-settings/spec.md).

## Goals / Non-Goals

- Use one frontend definition for curated settings, presets, defaults, validation, discovery, submission and capture.
- Bound repeatability to the managed keys, given a compatible installed engine. Keep ordinary scripts independent of private scene properties.
- Keep QYDP unchanged. Full engine enumeration, resetting arbitrary external keys, changing solver formulas, certifying other solvers and saving velocity checkpoints are outside scope.

## Decisions

### 1. Use the existing scene schema as the authority

Extend the descriptors in `model/solver_params.py` with units, solver applicability, exposure and preparation metadata. Audit the existing fields against the maintained solver before publishing. Share a versioned fitting definition between typed property defaults and the named preset. Keep common controls visible, group advanced settings, and keep debugging and arbitrary developer entries out of the public schema. Avoid scanning backend sources or probing keys by setting them. Unknown keys can be accepted silently.

Use the table in the solver settings spec for PDNewton. Preserve existing defaults for unrelated controls, including the current interactive drag behavior. The fitting preset targets PDNewton with PCG. An explicit incompatible solver choice with that preset is an error. Selecting another solver without a preset keeps its existing supported path. Do not submit PDNewton-specific defaults to other solvers that give the same keys different meanings.

### 2. Resolve by field and preserve intent

Use RNA storage presence to distinguish omitted properties from stored numbers. Let unset fields inherit current defaults without a file migration. A single custom entry that now has a managed name supplies a stored value if the typed field is unset. Coalesce identical definitions. Report divergent duplicate definitions by name and origin. Explicit configuration or a deliberate defaults reset can replace promoted entries, preserving unrelated custom data. Avoid version-wide rewriting and numeric heuristics.

Compute a managed snapshot in this order.

1. Start with typed defaults and explicit scene values for the target solver.
2. Overlay only the selected preset's fields, then the caller's validated dictionary.
3. Apply a separate step argument if present. Two explicit step values must agree at backend float precision. A separate step can override a preset or scene step.

Validate before touching live state. Accept integral numeric representations used by existing capture JSON, exact boolean encodings and valid enum choices. Reject lossy conversions, non-finite values and unknown public names with a field and recovery hint. Route the solver name through the solver argument. Copy outputs into ordinary JSON-safe values. Compute the configuration identifier from the solver and sorted normalized managed values at engine precision. Exclude source metadata, run UUID and timestamps, so the identifier survives saving and reopening.

### 3. Separate discovery, submission and persistence

| Public operation | Contract |
| --- | --- |
| `sim.parameter_schema()`, `sim.presets()` | Read the frontend contract without a run. Return independent copies. |
| `sim.parameters(source="scene")` | Return the resolved scene and its explicitly stored fields. |
| `sim.parameters(source="run")` | Return a current managed submission, validity, origin per field and current scene differences. Refuse a missing or stale binding. |
| `sim.prepare(solver=None, parameters=None, step_h=None, *, preset=None)` | Preserve existing positional calls. Attach an immutable snapshot to successful preparation. Extend the summary without removing existing keys. |
| `sim.configure(*, solver=None, parameters=None, step_h=None, preset=None, run_id=None)` | Use an explicit edit or a sole current run ID. A partial scene edit writes only requested fields. Persisting a run writes the solver and every managed value, including values matching defaults. |

Use one checked undoable write with preflight and rollback, including property presence and promoted custom entries. Verify scene readback after RNA conversion. Do not change the manual application toggle. Report when it is off. Reject writes while running, stepping or unsynchronized. Retire incompatible bindings and handle existing load, undo, reset and invalidation paths. Keep settings at Blender scene scope because all participating projects share a solver.

### 4. Share startup and make the boundary explicit

Apply the resolved block with the existing solver selector and bulk setter before payload binding. Send every owned key even when its value is zero. Coarse layer construction occurs at binding, so reapply changed structure with fresh input data. Keep a common resolver for panel application, capture of scene settings, standalone UI starts and scripted preparation. A scripted live transition takes the prepared block and timing limit directly. A subsequent standalone start takes its own scene block. Preserve animation's frame subdivision policy. Avoid changing the persistent panel toggle to convey a temporary run.

Keep the developer custom list as an explicit escape hatch. Identify known unverified names separately, with a process-level warning after submitting unmanaged values even when a file is reopened. Direct calls to QYDP are outside frontend observation. A fresh process is the reliable way to clear unknown keys. Always label the snapshot as a frontend submission. Never invent engine readback, clear arbitrary keys by writing zero, or infer solver support from the return of a setter.

Validate settings and scene preconditions before retiring a valid run. If a native call fails after submission begins, invalidate the uncertain binding, fail the start and surface the underlying cause. A frontend rollback cannot establish the state of an opaque engine after a native failure.

## Risks / Trade-offs

- **Old files can mix explicit and inherited settings** → show the field origins and resulting PCG schedule. A stored 7/13 with an unset first budget becomes 20 followed by six rounds of 13. Benchmark this separately from a fresh scene.
- **A wheel can predate the new keys** → verify the actual loaded engine and a behavioral fixture in release checks. A generic version string or matching configuration identifier alone cannot certify backend support.
- **An experiment can affect fields the frontend does not own** → only promise managed-key isolation. Keep developer warnings visible and document process isolation for research.
- **Fitting quality depends on the garment** → compare static fits, first sewing, a moving collider and layered cloth. Measure motion, strain, intersections and time over matched simulated duration. No bitwise trajectory guarantee.

## Migration Plan

Ship the schema, shared startup path and guide together. No mass conversion or automatic file save. Communicate that fields left unset follow new defaults. For a deliberate return to the old numerical budget, explicitly set the previous iteration counts and disable the first-budget override, coarse levels, step regularization, radial blending and adaptive speed together. Keep copies of intentionally saved scenes for rollback to an earlier add-on.
