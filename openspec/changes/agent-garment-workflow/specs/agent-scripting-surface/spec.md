## MODIFIED Requirements

### Requirement: Objects are addressed by name and results are plain data

Public calls SHALL continue to accept project and pattern names. Additional stable references MAY be used. No entity lookup SHALL require a process-only ID. Run tokens only guard transient simulation operations. High-level results SHALL remain JSON-safe, including `sim.read`. Only the explicit `qyapi.data` namespace MAY additionally return owned NumPy arrays. Neither layer SHALL return Blender objects, collections or borrowed pointers.

#### Scenario: Addressing by name

- **WHEN** a caller names a pattern that exists
- **THEN** the call acts on that pattern

#### Scenario: A name that no longer exists

- **WHEN** a caller names a pattern that was deleted or renamed
- **THEN** the call reports the missing name and changes nothing

#### Scenario: Two representations of one result

- **WHEN** a client reads synchronized positions from both layers
- **THEN** the high-level result serializes to JSON and the array result agrees numerically in the same space

## ADDED Requirements

### Requirement: An installed client can discover and recover

`capabilities` and `help` SHALL describe the installed public operations, units, coordinate spaces, side effects and available backend features, including existing span operations. Unknown engine identity fields MUST be labelled unavailable. Errors SHALL preserve the existing message and details and carry a stable code, relevant entity when known, affected members and a recovery hint.

#### Scenario: Different backend builds

- **WHEN** a client asks for an unsupported force or contact field
- **THEN** discovery reports its absence and the call returns an unsupported-feature error without invented numeric values

### Requirement: References survive valid edits

The surface SHALL distinguish instance, shared sketch, path, edge and seam identity, resolve references after renaming, undo and reload, and refuse ambiguous or deleted references. Topology edits SHALL report retained, replaced, split or removed references.

#### Scenario: An edge splits before another labelled edge

- **WHEN** the client inserts a vertex, saves and reloads
- **THEN** the unchanged edge still resolves to itself and the split result identifies the ordered replacement edges
