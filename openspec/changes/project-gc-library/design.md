## Context

GC Library already has a filtered thumbnail grid, a preferences-based user folder list, a process-wide component registry and named generator outputs. The registry executes Python files and indexes components by bare ID. The public component build describes outlines. The generator writes patterns before remapping attachments, and creates its own seams only on first placement. A failure after the first write therefore needs explicit recovery.

The garment interchange model already describes internal lines and signed fold angles. The component model currently describes loops and one-edge seam pairs. The existing pleated pattern is a jagged boundary benchmark. It does not define a folded skirt.

## Goals / Non-Goals

**Goals**

- Let an agent author a reusable component alongside a garment, then let a human vary it in GC Library with the same validation and results.
- Have one applied source revision per component per project, including after a failed update, a reopen or an undo.
- Prove the design with a meshable garment that actually folds and sews on the existing solver.

**Non-Goals**

- No integrated LLM, background file watcher, implicit execution on file open, automatic fit to an avatar, general 3D pre-fold tool, library marketplace, engine change or migration of all old components.
- The first recipe is a single-direction knife pleat. Box pleats and asymmetric variants can be authored later.

## Decisions

### 1. Bind multiple libraries to one document

A Blender document holds an optional list of libraries with stable IDs, display names and roots. Each Qianyi project (node tree) references one or more library IDs and records its own applied revisions. Component identity includes library ID. Renaming or reordering libraries cannot change existing bindings. Offer `//Qianyi/components/` for a saved file. Unsaved projects need an explicit absolute directory or a save first. Save As retains the original resolved folders unless explicitly relinked. Moving the entire directory preserves relative resolution. Two trees may share libraries and apply revisions independently.

Before creating any directory or library index the agent lists existing libraries, names the intended location and explains its purpose to the user. A clear destination requires notice only. Ask if ambiguous. Binding and scaffolding never silently initialize a library. Separate creation from granting execution trust.

Use a small declarative index of IDs, labels, entry files and declared local dependencies. Resolve each file relative to the selected root and verify containment after path resolution. Read listed files only. Keep script execution out of browsing and panel draw callbacks. Cache by project identity, binding, component ID and source digest including dependencies. A global search path would expose one open project to another's definitions. Qualify references by source and ID, preserve legacy bare-ID lookup for existing generators, and report ambiguous new requests with alternatives.

Project Python is trusted code. Approval belongs to local user preferences or an explicitly trusted headless workspace, never to an imported file. Opening a project, inspecting metadata or relinking a folder grants no execution permission. Respect Blender's applicable execution settings. Resolve modules privately under the actual extension package, without changing the import path. A missing or untrusted source leaves the saved garment viewable and detachable. Display status and offer relink. Never silently substitute a different component with the same name.

### 2. Distinguish source changes from instance changes

| User intent | Unit of change | Result |
| --- | --- | --- |
| Give this skirt 32 pleats | One generator and its mirror or instance children | Other skirts keep their values |
| Change the pleat construction or add a parameter | Every generator of that source in the named project | All advance together, each using its own values |
| Edit a detached skirt | Detached geometry | No future source propagation |

A successful project reload applies all affected instances of the requested component in one operation. There is no per-instance opt-out while linked. Preview is available before the update. The agent can run it without a separate UI confirmation. Neither saving a script nor drawing the panel triggers a rebuild. The selected generator continues to use the applied revision until a successful reload.

Store the last applied digest and a recoverable revision of the declared source bundle per project component, shared across its instances. Treat saved source as inert data on reopen. After undo or an external edit, a disk mismatch is a visible pending update. Never write an old file back over the author's edits. Rebuilding with an unavailable applied revision requires relink, explicit update or detach. A schema change preserves compatible keys, supplies defaults for additions and requires an explicit mapping for a rename, incompatible type, unit, removed field or value outside a new range. Existing numeric clamping for ordinary parameter edits remains in effect. Cross-field geometric failures report the conflicting values.

### 3. One UI and agent workflow

Proposed public operations, with final argument spelling subject to review:

| Stage | Operation | Observable outcome |
| --- | --- | --- |
| Locate | `components.libraries`, `components.bind`, explicit `components.create_library` | Document libraries, IDs, project bindings, roots, status, trust, read/write capabilities |
| Author | `components.scaffold` or edit the known file using normal file tools | Non-overwriting template, schema contract, source paths and stable component ID |
| Evaluate | Project-aware `components.list/info/build`, `components.preview_update` | Outlines, folds, seam runs, diagnostics and effect on all linked instances, without live changes |
| Create | `generators.create` | A named, editable parameter block and generated patterns |
| Tune | `generators.set_params` | One rebuild for the parameter map with resolved values |
| Revise | Project-aware `components.reload` with expected source and project revision | All linked instances advance together, or an actionable error identifies the failed one |
| Verify | `generators.get/list`, existing mesh and simulation APIs | Source, revision, parameters, linked objects, pending meshes, remaps and simulation validity |

Use explicit project selection for writes in ambiguous scenes. Existing no-argument reload retains its current global scope. Scaffolding only creates project files and declares them in the index. It refuses collisions. Agents edit ordinary text and need no general source-evaluation API. A preview records a revision token covering source, affected instances, parameter values and attachment state. Recheck before mutation. A single-call UI reload builds this plan internally.

In the sidebar put project, personal and built-in filters above responsive thumbnails. Draw outlines, crease directions and internal lines with a consistent scale per component. Distinguish project components with names and badges. Show the selected source's linked instance count, update state and file action. Expose the selected instance's values below, with units and a compact report. Cache previews by source revision and example inputs. Render failures yield a placeholder. Support narrow panels and keyboard search. Never build a scene mesh for a thumbnail.

### 4. Validate all affected outputs before publishing

Use the existing pure pattern library, with optional named internal line paths, fold angles in radians and stable seam keys with ordered directed spans. Adapt the existing garment validation and landing logic. A second generator-specific serialization of the full garment would duplicate the geometry contract. Old outline-only components and first-generation seam definitions remain valid. Project components using managed outputs declare ownership explicitly. Arbitrary scene-mutating hooks cannot participate in this transaction.

1. Resolve the requested revision, enumerate all affected generators and copies, migrate each parameter map and produce plain validated descriptions. Compare against the applied version. Report user edits to generator-owned topology and any attachment losses.
2. Build candidate data in isolation. Validate winding, material-space internal paths, endpoints, meshability, orientation, stitch pairing, schema and external references for the complete set. Do not register candidates as live simulation participants or create preview undo entries.
3. Freeze callbacks during publication. Reuse surviving pattern slots and compatible edge identities. Reconcile owned fold and seam keys, remove obsolete owned elements and preserve fabric, layer, grain, placement, mirror state and other user overrides. Remap external attachments once after all updated endpoints exist. Never delete a user seam silently. Reject ambiguous or lossy remaps during project-wide updates and report the conflicting references. Existing manual seam editing keeps its own rules.
4. Keep a rollback record of affected data and bindings until the final checks succeed. Restore the prior group on any late failure, including a failure in the last instance. Publish one undoable scene operation. A caught exception or an undo flag alone cannot restore partially mutated collections. Undo and redo restore saved data without importing current disk code.
5. Refuse active simulation or unsynced results before mutation. Preserve normal deferred mesh policy, mark seam neighbours pending and invalidate incompatible simulation state after success. Require a fresh prepare for changed topology. No automatic simulation or timed remeshing.

### 5. Acceptance garment and geometric checks

Use one rectangular skirt body and one waistband. Define W as the closed waist circumference without allowance or ease, H as the body drop below the band, N as the integer count, and D as the single turnback depth. Use a fixed 35 mm band height for the fixture. All lengths below are millimetres.

- Finished pitch p = W/N. A repeat consumes L = p + 2D. Flat body width is W + 2ND. Use 0 < D < p, with additional checks for resolvable fold spacing at the chosen granularity.
- Set f = (p - D)/2. Within a repeat, place the two creases at f + D and f + 2D with opposite signed target angles and a consistent edge orientation. After ideal flat folding the top advances p. Measure the sign in the material frame, including under mirroring.
- Candidate top correspondence maps [0,f] and [f+2D,L] to consecutive band ranges [0,f] and [f,p]. The two material points at the mouth must meet the same band point. Skip the underfold in the band walk. Avoid sewing the full expanded width uniformly to the waistband, which would gather the skirt. Validate shared endpoints, sampling and closure with a single repeat first. If a stabilizing short tuck is necessary it must be an explicit owned constraint using existing facilities, with no duplicate or conflicting pairs.
- Close the body and band sides with compatible orientation. Do not count a coincident flat layout or a pre-simulated asset as success. Record initial 3D placement and boundary conditions. A reproducible fixture may support the waistband and supply a small documented seed deformation. It must let the skirt body move freely and demonstrate that the fold targets affect the final shape.

| W | H | D | N | Finished pitch | Flat body width | Opposite fold pairs |
| --- | --- | --- | --- | --- | --- | --- |
| 720 | 600 | 10 | 16 | 45 | 1040 | 16 |
| 720 | 600 | 10 | 24 | 30 | 1200 | 24 |
| 720 | 600 | 10 | 32 | 22.5 | 1360 | 32 |

The first experiment compares a folded repeat with identical geometry and zero target angles. Then run the three closed skirts at a declared granularity and fixed physical duration with the existing PDNewton solver. See the acceptance spec for gates. Two independent instances with different parameter values must survive a source revision, save/reopen and undo. A third instance in another project and a detached copy must remain unchanged.

## Risks / Trade-offs

- [Overlapping top constraints can break section linking] → Test one repeat before expanding the schema. Verify exact pairs, monotone band coverage and fold mouths.
- [Large batches can temporarily duplicate mesh data] → Measure peak memory and stage only affected groups. Keep external links available for validation.
- [Dynamic Python can have external side effects] → Only load trusted sources, require pure builders, and limit rollback promises to managed Blender data.
- [Source revision and Blender undo have different lifetimes] → Retain the applied revision and explicitly expose mismatches. No hidden disk rewrites.
- [More pleats can exceed mesh resolution] → Report local fold spacing and a usable granularity, never silently lower the count.

## Migration Plan

Introduce the project binding as optional metadata. Existing generators keep their source semantics until explicitly linked. A disabled binding leaves last-good outputs accessible. Rollback of the feature uses detach or the prior saved file. Component projects do not require changing the installed extension or QYDP.
