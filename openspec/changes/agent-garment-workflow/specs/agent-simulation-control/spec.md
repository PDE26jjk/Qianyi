## ADDED Requirements

### Requirement: Prepared input identity

A successful preparation SHALL return a fresh run ID and an ordered participant table with object roles, owner references, offsets, counts and available mesh signatures. Effective seams SHALL use only those cloth entries. Changes to bound inputs outside supported dynamic updates, undo, reload and re-preparation MUST prevent stale work from being applied. Excluding all cloth SHALL refuse a run.

#### Scenario: Change after preparation

- **WHEN** a caller prepares, excludes a panel and steps with the old binding
- **THEN** no old vertices are applied and the error requests fresh preparation

### Requirement: Controlled motion and synchronization

A client SHALL be able to register a collider, supply fixed-topology collider and attachment target trajectories, advance an exact count of physical substeps within explicit time or step bounds and choose sampling and writeback cadence. The default `sim.step` SHALL remain synchronous. Explicit deferred advances SHALL label unsynchronized results and require sync or explicit discard before conflicting operations. Reads MUST identify their data source. Optional velocities, forces, contacts, convergence and timings SHALL reflect backend capability.

#### Scenario: A moving human mesh

- **WHEN** a caller advances one 24 fps frame with a 2.4 ms upper limit using solver-step timing
- **THEN** it obtains 18 equal updates covering the full frame and the last sample reaches the target

#### Scenario: Deferred writes

- **WHEN** an agent advances without writing to Blender and then syncs
- **THEN** the initial scene positions are unchanged before sync and synchronized positions agree with the final sample afterward

#### Scenario: Replaced collider topology

- **WHEN** the next trajectory refers to a different vertex order or count
- **THEN** advancement refuses that input before the first affected substep
