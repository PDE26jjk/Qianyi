## ADDED Requirements

### Requirement: Author complete patterns from public data

A client SHALL be able to create, export and update named patterns, straight edges, cubic handles, spline interpolation points, named internal paths, holes, fabric definitions and assignments, grain, sampling, layer, pressure, symmetry and simulation state using public data. It SHALL be able to measure path lengths, area and perimeter and invoke division, corners, fan, cut, offset, merge and existing copy modes without gestures. Existing generated-pattern restrictions SHALL apply.

#### Scenario: A curved quilting route

- **WHEN** an agent creates a panel with a named interpolating internal path and reads it back
- **THEN** the result identifies each ordered control coordinate, the path, its measured length in mm and its owner

#### Scenario: Edit using a geometric tool

- **WHEN** a script divides a sewn edge without an editor
- **THEN** the returned mapping covers the resulting edges and the same seam and instance rules apply as in the editor

### Requirement: Checked batches and explicit rebuilding

A checked authoring batch SHALL validate all members and either apply the entire batch or restore its prior state. Pending edits SHALL identify affected connected patterns. With automatic rebuild disabled, no timer SHALL remesh them. An explicit rebuild or simulation preparation SHALL synchronize the required connected grids before use. Undo grouping alone SHALL NOT be advertised as rollback.

#### Scenario: Deferred sampling

- **WHEN** a client edits a stitched panel with automatic rebuild off and then requests its rebuild
- **THEN** linked sampling changes are reported, their grids are synchronized and unrelated clean panels keep their signatures

#### Scenario: Invalid final member

- **WHEN** a checked batch contains an invalid final fabric assignment
- **THEN** earlier valid members remain unchanged in background mode
