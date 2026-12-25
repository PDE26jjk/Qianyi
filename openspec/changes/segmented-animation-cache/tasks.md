## 1. Checkpoints
- [x] 1.1 Add a validated PDNewton dynamic state interface and tests for restore and rejection.
- [x] 1.2 Verify velocity, sewing, plastic and driven-boundary state across a restart.

## 2. Recording and playback
- [x] 2.1 Implement atomic segmented RAM and disk storage, invalidation, clearing and sparse playback.
- [x] 2.2 Integrate sequential recording guards, compatible resume, driver replay and rollback on rejection.
- [x] 2.3 Show ranges, bytes, timeline bands, storage and clear/resume controls.

## 3. Validation
- [x] 3.1 Check out-of-order segments, overwrite, discontinuities, reopen, stale and corrupt cache handling.
- [x] 3.2 Measure restart continuity and disk time and space costs. Document limits and validate the change.
