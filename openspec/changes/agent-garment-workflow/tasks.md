## 1. Compatibility and discovery

- [x] 1.1 Inventory public calls and add capabilities and help metadata. Compare the installed background index with exported methods, including add/remove/move span and actual backend availability.
- [x] 1.2 Extend structured errors while retaining message and details. Exercise an unknown label and an unavailable backend field without showing a dialog.
- [x] 1.3 Expose project-scoped references and geometry revisions. Verify rename, instance copy, split, merge, delete, undo and reopen, including ambiguous names and stale references.
- [x] 1.4 Establish compatibility with the existing script surface. Run `tools/probe_agent_api.py` and check that the existing high-level results still serialize to JSON.

## 2. B layer reads and sewing topology

- [x] 2.1 Expose material curves, path samples, boundaries and source locations. Compare spline samples and reversed endpoints to the editor.
- [x] 2.2 Implement field-selected single, batch and scene mesh reads. Check shapes, ownership, transforms, adjacency, units and no mesh rebuild on a pending read.
- [x] 2.3 Expose directed sections and local needle pairs with owner and span provenance. Compare every row for partial, reversed, mirrored, internal and unequal-break seams using `tools/check_sewing_pairs.py` and a generated fixture.
- [x] 2.4 Add connected groups and virtual weld maps. Verify junctions merge transitively, designed and active seams differ on exclusion, and physical closure is unavailable without a backend signal.
- [x] 2.5 Publish one run table shared with capture. Compare mesh order, offsets, stitch arrays and owner identities after excluding and restoring a flap, then verify all-excluded preparation fails.

## 3. B layer writes and mapping

- [x] 3.1 Implement guarded local/world pose, rigid transform and UV batch writes. Verify a reflected instance round trip and zero mutations on singular transforms, nonfinite data or a stale final member with equal vertex count.
- [x] 3.2 Expose pending components and explicit rebuilding. With auto-rebuild off, observe no timed rebuild and exactly the required connected grids synchronized on request.
- [x] 3.3 Provide reusable barycentric correspondences with validity and distances. Interpolate an affine field exactly within float tolerance, transfer a sleeve and reject changed source order.
- [x] 3.4 Support dense and sparse fixed and attached weights and path selection. Verify isolated pins and continuous groups after resampling and reject invalid indices without partial writes.

## 4. Portable garment data

- [x] 4.1 Define the v1 field table, defaults, ID scopes and numeric tolerances. Supply a complete minimal document and a two-sided internal seam example that parse with the standard JSON library.
- [x] 4.2 Implement Blender-free dictionary and JSON round trips in `patternlib`. Verify finite data, version and reference errors with locations, and identify the remaining live validation steps.
- [x] 4.3 Adapt finalized components and whole-edge seam declarations. Verify positional labels, one-to-many polyline expansion, direction, arc conversion and existing component defaults with `Qianyi/patternlib/tests/run_tests.py`.
- [x] 4.4 Preserve native spline controls, internal paths, holes, symmetry, shared sketches and mirrored placements. Compare the normalized design after serialization without Blender or CUDA.

## 5. A layer authoring and exchange

- [x] 5.1 Add named pattern, path and fabric creation, full readback, checked edits and measurement. Compare lengths, area and perimeter against a known panel and preserve existing generator ownership rules.
- [x] 5.2 Expose division, corner and fan operations through shared geometry logic. Compare the resulting control geometry and remapping reports with editor operations.
- [x] 5.3 Expose cut, offset, merge and existing copy modes. Verify retained identities and internal rail ownership after a topology change.
- [x] 5.4 Add complete seam creation, side replacement, reversal, reordering and batch validation. Verify a pocket and a two-to-three side seam including mismatched break positions, and refuse a span crossing pattern owners.
- [x] 5.5 Stage checked garment imports and creation batches. Induce a conflict at the final seam and verify no staged objects, edits or active-project changes survive in background mode.
- [x] 5.6 Export resolved designs with explicit omissions and import ID maps. Compare a generated and a hand-drafted garment after reimport, including placement, sewing identity and editable detached geometry. Reject solver packages.
- [x] 5.7 Verify the complete import in an interactive session takes one undo step, and repeat without an undo stack. Measure linking and rebuilding on a many-panel fixture.

- [x] 5.8 Preserve source attribution and report counts, remaps, conversions, omissions and errors. Verify duplicate display names and unrelated sidecar files with a generated neutral document. Document the native IO registry delegation boundary without adding third-party format support.

## 6. Controlled fitting and recovery

- [x] 6.1 Add explicit collider and attachment trajectories with topology validation. Drive a moving fixture at 24 fps and a 2.4 ms limit, count 18 equal updates and verify the final target.
- [x] 6.2 Implement bounded advances, sampling and deferred synchronization. Compare eager and deferred results within documented tolerance, check stale run rejection and prevent accidental loss of pending results.
- [x] 6.3 Report supported solver fields, actual substeps, elapsed time and stop reason. Verify an unsupported field is distinguished from a measured zero.
- [x] 6.4 Add rigid, reflected and custom placement plus named pose save and restore. Reopen and run two pressure trials from the same positions. Confirm a remesh refuses the entire restore until explicitly mapped.
- [x] 6.5 Implement compact diagnostics and indexed evidence for nonfinite positions, seam gap, strain and pin drift. Compare with independent direct calculations on a generated garment.
- [x] 6.6 Add self and collider intersections, adjacency policy, closure and oriented volume checks. Verify a seam neighbour, a true crossing, an open shell and a closed shell with known volume.

## 7. Alpha acceptance

- [x] 7.1 Ship the public reference, an agent guide and a headless example. Verify discovery alone provides the required calls, units, sync semantics and error recovery.
- [x] 7.2 Run a fresh client from an empty scene through drafting, curved placement, fitting, diagnosis, saving, reopening, revising a dimension and fitting again. Verify no private add-on imports, direct engine calls or machine-specific assets are needed.
- [x] 7.3 Rehearse the Polar workflow with an explicitly supplied local input where available. Compare 64 panels, 178 seams, 24 quilting routes and both unequal-break trouser seams. With matching sampler settings compare all 4,874 needle pairs by owner and material location. Record build identity and any sampling differences, and keep the generated fixture independently runnable.
- [x] 7.4 Run the existing API, sewing, validity and capture checks and `openspec validate agent-garment-workflow --strict`. Record any remaining limitations and verify ordinary editor and script workflows still agree.
