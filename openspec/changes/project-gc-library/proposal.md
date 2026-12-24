## Why

GC Library already builds parameterized outlines, but a project cannot reliably identify the component source that produced its garments. An agent changing a pleated skirt needs a repeatable way to update every linked instance, including fold geometry and waistband stitching, while protecting the user's other work.

## What Changes

- Associate multiple named libraries with one Blender document. Qianyi projects reference their IDs. Agents announce the destination and purpose before creating a library and ask when the target is ambiguous. Keep personal and packaged sources available.
- Give agents a documented author, validate, preview, create and update workflow through the same services as the UI.
- Apply a source revision to all linked instances of that component in the target project together. Preserve different instance parameters. Keep ordinary parameter edits local to the selected generator.
- Support generated internal folds and regenerated component-owned seams. Preserve compatible user attachments and report conflicts before applying.
- Qualify the workflow with a simulated knife-pleated skirt with adjustable pleat count, waist circumference, skirt length and pleat depth.

## Capabilities

### New Capabilities

- `project-component-library` — project binding, trusted source resolution, revision handling and portability.
- `parametric-pleated-skirt` — inspectable skirt geometry, stitch correspondence and physical acceptance.

### Modified Capabilities

- `agent-pattern-generators` — project-aware discovery and staged source updates with per-instance reports.
- `pattern-generator` — group-wide revision application, ownership and recovery.
- `parametric-pattern-library` — optional internal fold paths and directed seam runs.
- `pattern-library-browser` — project scope, thumbnails, revision state and instance controls.

## Impact

The work affects the frontend registry, generator metadata, pattern specification and landing, seam remapping, GC Library, qyapi and public examples. Existing built-ins, user components and files without a project library keep their current lookup and parameter behavior. Use the existing simulation backend. No external package, Blender installation write, proprietary format integration or new solver is planned.
