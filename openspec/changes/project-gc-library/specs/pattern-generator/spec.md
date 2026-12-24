## ADDED Requirements

### Requirement: Publish a project source to all linked instances together

A project component revision SHALL apply to every generator linked to that component in the requested project, including their instance and mirror chains, as one undoable scene operation. Each generator SHALL retain its own compatible parameter values. Ordinary edits to one generator's parameter map SHALL remain local to its group.

#### Scenario: Different sizes in one file
- **WHEN** two linked skirts have different pleat counts and the agent updates their component
- **THEN** both advance to the same revision while keeping their individual dimensions and counts
- **AND** detached garments, unrelated components and another tree sharing the folder remain unchanged

#### Scenario: Instance-only tuning
- **WHEN** a user changes the first skirt from 24 to 32 pleats
- **THEN** only its group and dependent attachments are rebuilt or invalidated and the second skirt retains its original count

#### Scenario: Compatible schema and incompatible schema
- **WHEN** a revision adds an optional parameter with a default
- **THEN** all linked instances receive the default without losing existing values
- **AND** incompatible changes require an explicit migration before any instance advances

### Requirement: Reconcile owned outputs and protect user work

The project update SHALL reconcile component-owned seams and fold lines by stable keys on every regeneration, preserve compatible panel identity, placement, fabric, collision layer and grain, and validate external attachments once both endpoints exist. Lossy external remaps and unacknowledged edits to owned geometry MUST block a source update with specific diagnostics.

#### Scenario: A revised panel is attached to a handmade panel
- **WHEN** the revision retains the referenced edge labels and changes the number of folds
- **THEN** the user seam remains connected with its direction and normalized positions, obsolete folds disappear and generated seams occur exactly once
- **AND** affected neighbours are marked for any deferred mesh work

#### Scenario: A referenced edge disappears
- **WHEN** a proposed revision would orphan a user seam
- **THEN** the preview identifies the affected seam and the project stays on the prior revision

### Requirement: Recover from a failed batch and undo a successful one

Source publication SHALL reject active writers and deferred simulation results before mutation. It SHALL validate all instances before committing, restore managed state on any failure, and invalidate incompatible simulation data after successful changes. Undo and redo MUST NOT execute project Python or overwrite disk edits.

#### Scenario: The last instance fails
- **WHEN** a build is invalid or a write to the last instance fails after another was changed
- **THEN** the prior revision, generator values, panels, mesh data, folds, seam references and user assignments remain intact across the project
- **AND** the failure identifies the instance and cause

#### Scenario: Undo after source publication
- **WHEN** the user undoes one successful batch and then redoes it
- **THEN** all instances move back and forward together and disk content remains unchanged
- **AND** a revision different from disk is indicated as such
