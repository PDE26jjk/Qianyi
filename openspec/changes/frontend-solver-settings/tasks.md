## 1. Frontend defaults and compatibility

- [x] 1.1 Audit the maintained scene descriptors, add metadata and the immutable fitting_v1 values, and compare fresh RNA, Load Defaults and preset values with every row in the spec.
- [x] 1.2 Resolve stored fields, promoted custom settings and conflicts. Reopen generated fixtures with unset counts, explicit 5/2 and explicit 7/13 plus a custom warm_start. Verify field origins and no file rewrite.
- [x] 1.3 Add a shared validator and overlay resolver. Exercise unknown keys, invalid types, finite ranges, equal and conflicting step arguments, empty overrides and preservation of unrelated scene fields. Check failures precede mutation.
- [x] 1.4 Group tuning controls and update labels and translations. Verify ordinary controls show fitting defaults while experimental and diagnostic fields remain separate.

## 2. Public queries and authoring

- [x] 2.1 Expose parameter_schema, presets and scene parameters through qyapi discovery. Verify JSON serialization, independent return values, valid defaults, units and absence of unofficial engine keys.
- [x] 2.2 Extend prepare with a keyword-only preset and complete managed submission. Verify existing positional calls, scene overlays, a shorter step, a zero-gravity override followed by an empty dictionary, and A/B/A submission equality.
- [x] 2.3 Add run snapshots, source labels, normalized identifiers and current scene differences. Verify stale, failed and unprepared runs cannot return a previous snapshot and known external settings are identified.
- [x] 2.4 Implement configure for partial edits, preset application and current run persistence. Verify actual RNA readback, one interactive undo, rollback, stale run rejection, deferred write protection and new-process reopen equality.

## 3. Shared application and timing

- [x] 3.1 Route panel application, JSON input and scene capture through the managed settings contract. Check capture against scene values, reject duplicate conflicts and verify the developer escape hatch is explicitly unverified.
- [x] 3.2 Integrate standalone free and animation starts with the common resolver in the protected simulation manager after maintainer approval. Verify complete submission before binding, manual control with automatic application disabled and startup refusal on application failure.
- [x] 3.3 Pass the prepared API snapshot and step limit into live startup. Verify temporary means temporary across stop, restart, reload and a subsequent standalone start. Check one 24 fps interval with a 2.4 ms limit and solver-step timing gives 18 equal updates.
- [x] 3.4 Check invalidation and rebuild against the binding lifecycle. Verify altered coarse settings require fresh input data, no previous successful binding survives a failed native submission, and a preflight refusal preserves prior valid work.

## 4. Documentation and acceptance

- [x] 4.1 Update the public API reference, help and fitting guide with discovery, temporary tuning, explicit persistence, inherited defaults, developer limits and rollback. Run the documented sequence without private scene access.
- [x] 4.2 Run existing frontend API, garment, scene capture and moving cuff checks on generated scenes. Record the loaded engine identity and any behavioral change caused by newly inherited settings.
- [x] 4.3 With explicit scene arguments only, compare fresh and interleaved 300-step runs on the saved fitting example. Check equal managed settings, report height drift, sash motion, strain, seam gaps, intersections and elapsed time. Investigate drift exceeding 5 mm or intersections at steps 120 and 300 for this fixture.
- [x] 4.4 Recheck the layered garment with stored 7/13 and inherited first budget, including drag response and time per simulated second. Compare a separated-panel sewing case and a moving collider before recommending broader defaults. Record limitations separately from configuration equality.
- [x] 4.5 Run `openspec validate frontend-solver-settings --strict` and inspect the repository diff for unrelated changes. Verify no backend modifications or bundled binary replacements.
