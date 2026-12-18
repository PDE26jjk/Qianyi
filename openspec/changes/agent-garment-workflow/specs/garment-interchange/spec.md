## Purpose

Allow agents to exchange editable garment designs and validate them before launching Blender.

## ADDED Requirements

### Requirement: Traceable conversion with isolated inputs

Native imports SHALL preserve optional source identity separately from document and live identity. They SHALL return per-kind counts, ID mappings, conversions, omissions and located errors. Required unsupported geometry MUST fail atomically. V1 SHALL read only the explicitly selected JSON document.

#### Scenario: Duplicate source names and unrelated files

- **WHEN** two different instances with the same source name and distinct document IDs are imported next to unrelated binary data
- **THEN** both instances retain their own source attribution and map to distinct live references, renames are disclosed and the other files are ignored

### Requirement: One versioned design in memory and on disk

The library SHALL accept and emit the same v1 garment data as a dictionary and UTF-8 JSON without Blender or the engine. It SHALL round-trip shared sketches, named outline and internal paths, holes, spline controls, handle types, instance placement and mirror state, symmetry, fabric properties, panel settings and ordered directed sewing spans. The reader MUST validate units, finite values, version, unique IDs, path continuity and references before mutating a project. It SHALL identify checks deferred to a live engine.

#### Scenario: Independent design round trip

- **WHEN** a client serializes and reloads two mirrored instances of one sketch with a curved internal line
- **THEN** the instances retain distinct IDs, one shared sketch and the original oriented curve, placement, materials and seam references

#### Scenario: Invalid reference or unsupported version

- **WHEN** a document uses an unknown version or points at an absent internal edge
- **THEN** the caller receives a field location and reason and no project or mesh is changed

### Requirement: Component output remains usable

The public conversion SHALL accept existing finalized components with their declared seams. It MUST preserve the original edge to landed path correspondence, including direction through any expansion. Existing component constructors, labels, defaults and generator behavior SHALL continue to work.

#### Scenario: One source edge becomes several edges

- **WHEN** a declared reversed seam uses a polyline with intermediate points
- **THEN** the converted side traverses all resulting segments in reverse order and reaches the original endpoints

#### Scenario: Positional labels

- **WHEN** a finalized component has automatically assigned edge labels
- **THEN** conversion succeeds without treating those labels as new user declarations

### Requirement: Import is isolated and export reports omissions

Import SHALL create an editable project atomically, mapping document IDs to project references. Failure MUST preserve the prior active project and its objects even without undo. Export SHALL include resolved generator geometry, disclose generator detachment and omitted scene data and exclude executable content. A solver capture MUST NOT be accepted as an editable design.

#### Scenario: Last seam cannot be linked

- **WHEN** the last of many imported seams is refused after earlier ones were accepted
- **THEN** the caller receives the failing seam ID, no partial project remains and the original project stays active

#### Scenario: Generated and draped garment

- **WHEN** a fitted generator output with edited UVs and pins is exported and imported
- **THEN** the report identifies omitted pose, UV and pin state and detached generator links, and the resulting pattern geometry and authored sewing paths remain editable
