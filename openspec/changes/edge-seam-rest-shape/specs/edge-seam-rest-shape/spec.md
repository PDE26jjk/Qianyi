## Purpose

Let a designer fold a material path or shorten selected edges and seam sides while retaining editable paper geometry.

## ADDED Requirements

### Requirement: Material path controls

Entities and qyapi SHALL identify the target and its sharing scope. Internal segments with two incident cloth faces SHALL support a signed rest fold angle. Outline and internal segments SHALL support signed shortening. A seam SHALL have one fold angle and two independently editable side shortenings. A selected half SHALL identify its side unambiguously. Unassigned settings SHALL preserve earlier behavior.

#### Scenario: Shape a gather

- **WHEN** the designer sets side A shortening to 10 percent on a seam with side B untouched
- **THEN** only A's covered edges receive a relative rest-length change of −0.10, the paper lengths and stitch pairs stay unchanged and the UI distinguishes the input from measured cloth strain

#### Scenario: Fold a shared internal segment

- **WHEN** the designer gives an internal segment a positive fold angle
- **THEN** Entities identifies affected sketch instances and each eligible instance folds toward the same material side, including a reflected instance

### Requirement: Resolve the actual mesh

The simulation and capture SHALL assign rest-shape data in final per-object mesh-edge order. A rest angle of zero SHALL mean flat. The UI SHALL show degrees and percentages. Public numeric data SHALL specify radians and dimensionless shortening fractions. Values at or beyond full shortening and non-finite values MUST be refused. Ambiguous or unrepresentable hinge assignments MUST identify their source before binding.

#### Scenario: Reversed and discontinuous paths

- **WHEN** two noncontiguous spans including a reverse span are sewn to one longer edge and the grid is regenerated
- **THEN** only the new mesh edges on covered intervals receive values, no edge connects separate runs by inference and the seam hinge uses side A regardless of selection

#### Scenario: One target receives incompatible settings

- **WHEN** two sources require different angles on one mesh edge or a fold would also change an unintended hinge
- **THEN** preparation identifies the affected sources and refuses the ambiguous assignment without binding a partial result

#### Scenario: Incompatible bending model

- **WHEN** a nonzero fold is requested with a bending model that ignores rest angles
- **THEN** the frontend reports the incompatibility before simulation and leaves the chosen model untouched

### Requirement: Preserve authored intent

Edits SHALL be undoable and survive save, reopen, native design exchange and supported topology edits. An edit MUST invalidate incompatible simulation bindings without triggering mesh resampling for a rest-only change. Removed or ambiguous targets SHALL be reported.

#### Scenario: Persist and remesh

- **WHEN** an agent saves, reloads and changes granularity after setting a fold
- **THEN** the authoring record stays on the same material path and the next preparation recalculates the affected edge indices

#### Scenario: Modify an existing run

- **WHEN** shortening changes after preparation
- **THEN** the old stepped binding cannot advance, a pending deferred write is protected and no background rebuild is scheduled
