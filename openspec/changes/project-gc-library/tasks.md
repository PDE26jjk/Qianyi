## 1. Prove the pleat construction first

- [x] 1.1 Build a single-repeat fixture with existing public geometry and sewing operations. Inspect paired positions, both mouth endpoints, direction and section lengths against the material coordinates in the design.
- [x] 1.2 Compare signed folds with a zero-target control under identical PDNewton conditions. Record signed mid-height bends, stitch gaps and visible shape. Resolve any mouth constraint conflict before freezing the component format.
- [x] 1.3 Qualify a closed 24-pleat reference using that repeat. Document reproducible placement, waistband support, mesh resolution and a one-second physical run. If the reference fails, review the construction before expanding the library work.

## 2. Resolve a project library

- [ ] 2.1 Support multiple named libraries per document and per-project ID references. Check duplicate component IDs, reordering, unsaved files, Save As, moving and legacy files.
- [ ] 2.2 Implement metadata-only discovery and local trust checks. Verify that browsing, opening and relinking never execute a sentinel file and that escaped files are refused.
- [ ] 2.3 Isolate module names, scoped registry entries, thumbnail keys and revision digests. Verify duplicate IDs across two trees, global user folders and built-ins, including a same-size helper edit.
- [ ] 2.4 Preserve last-good outputs and source metadata across reopen. Verify missing sources can be relinked or detached without data loss or silent substitution.

## 3. Describe and rebuild owned geometry

- [ ] 3.1 Add optional named internal paths, signed folds and ordered seam spans to the pure component description. Verify determinism, invalid references, reversed and disjoint runs, and legacy components with the pattern library suite.
- [ ] 3.2 Land fold paths and preserve semantic endpoints through mesh sampling. Compare mirrored fold orientation and assert that a fold ending on a seam produces no empty section.
- [ ] 3.3 Reconcile owned paths and seams during regeneration. Verify the 16 to 24 to 32 to 16 sweep removes obsolete elements without duplicating stable outputs.
- [ ] 3.4 Validate external attachments against all candidate outputs. Verify compatible remapping, explicit loss diagnostics and preservation of fabric, placement, grain and layers on surviving slots.

## 4. Apply source changes across the project

- [ ] 4.1 Stage all linked generators with their own values and detect schema conflicts. Verify new defaults, incompatible changes, stale previews and a failing second instance with no live mutation.
- [ ] 4.2 Publish validated outputs in a single undoable operation. Inject a late failure and compare prior mesh, fold, sewing, assignment and revision snapshots for the entire affected group.
- [ ] 4.3 Verify one undo and redo restore both linked instances without executing source or writing to disk. Check a different project, a detached skirt and unrelated generators stay unchanged.
- [ ] 4.4 Respect deferred meshes, pending simulation writes and active runs. Verify linked neighbours are marked stale, old simulation state cannot be reused, and a fresh prepare succeeds.

## 5. Expose the workflow

- [ ] 5.1 Document and expose library listing, explicit creation, binding, scaffolding and qualified builds. Verify pre-creation path and purpose notice in an agent transcript and no silent creation on ambiguous targets or collisions.
- [ ] 5.2 Implement preview, reload and per-instance API reports over the same update service as the panel. Compare agent and UI results and confirm no changes on preview or stale application.
- [ ] 5.3 Add responsive source filters, cached thumbnails, affected-instance counts, parameter controls and relink actions. Verify narrow and wide panels, failed thumbnails and no file execution or meshing on redraw.
- [ ] 5.4 Provide a public component authoring guide and a reproducible example. Verify the workflow in a clean project using only public documentation, project files and qyapi.

## 6. Accept the full skirt workflow

- [ ] 6.1 Author the adjustable skirt as a project component. Verify flat dimensions, crease counts, direction, pitch, resolution errors and independent waist, drop and depth edits.
- [ ] 6.2 Create two different sizes, update the shared construction, then tune one instance. Compare both parameter maps and stable identities before and after save, reopen, undo and redo.
- [x] 6.3 Simulate the 16, 24 and 32 pleat skirts for at least one second each. Retain configuration, geometry checks, signed fold metrics, gap percentiles, maximum gaps, intersections and final views, and evaluate every gate in the skirt specification.
- [ ] 6.4 Run the existing generator, sewing and simulation regressions. Record update latency and peak memory for one and multiple instances and confirm the OpenSpec change passes strict validation.
