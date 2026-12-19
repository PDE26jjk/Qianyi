## 1. Manual airflow

- [ ] 1.1 Confirm the protected frontend files before editing. Inventory the existing scalar inputs and verify neutral defaults against the installed PDNewton build.
- [ ] 1.2 Add the collapsed Wind controls, typed settings and public discovery. Check unit conversion, range errors, legacy custom names and an explicit Off overriding saved turbulence.
- [ ] 1.3 Expose scene, temporary and run-time APIs. Verify a scripted direction change, a clean Off transition and a second scene in the same process without reusing the first vector.
- [ ] 1.4 Run a pinned swatch with zero, positive and negative wind. Verify displacement direction, finite output and independent pressure behavior.

## 2. Blender Wind binding

- [ ] 2.1 Add explicit source selection and conversion scale. Verify a rotated, parented and scaled Wind object gives the expected normalized direction and signed speed.
- [ ] 2.2 Sample keyframed fields on the main thread for timeline and free runs. Verify no worker reads Blender source data, equal repeated samples coalesce and a lost source stops safely.
- [ ] 2.3 Display the resolved vector and limitations. Verify falloff and unsupported field types cannot silently appear to be modeled.

## 3. Persistence and acceptance

- [ ] 3.1 Preserve source identity and authored values across rename, save, reload and undo. Verify capture reports the evaluated numeric sample and timestamp.
- [ ] 3.2 Compare a reconstructed scripted gust sequence with the public wind path at identical sample boundaries. Record timing and response separately and check unchanged binding identity.
- [ ] 3.3 Verify cleanup on stop, stale run, source deletion and file replacement. Repeat the managed solver regression, document a manual and an animated example, and run strict change validation.
