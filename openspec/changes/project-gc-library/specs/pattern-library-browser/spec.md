## ADDED Requirements

### Requirement: Browse by source and inspect the affected instances

GC Library SHALL support project, personal and built-in filters alongside text and category filters. It SHALL show source and revision state, a thumbnail, linked instance count, component actions and an instance parameter panel with units. The selected component's update action SHALL make the scope of the change visible.

#### Scenario: Change a value or change a definition
- **WHEN** a user opens a component linked to two generators
- **THEN** the panel identifies the selected instance for parameter edits and both affected instances for a component revision

#### Scenario: Narrow panel and unavailable source
- **WHEN** the region narrows or a component cannot generate a preview
- **THEN** a legible name, source, state and relevant recovery action remain reachable without hiding other entries

#### Scenario: Multiple libraries in one file
- **WHEN** the user browses two libraries with matching names for some components
- **THEN** the panel offers filtering by library, displays the selected root and identifies the target library and linked instances before an update

### Requirement: Cache previews without mutating the scene

The browser SHALL show distinct outlines and internal folds in a cached example preview. It MUST NOT run component scripts or mesh builds during panel redraw.

#### Scenario: Repeated draws and a revision change
- **WHEN** the user scrolls or resizes the browser after one source revision changes
- **THEN** unrelated thumbnails remain reusable and the changed thumbnail is refreshed outside the draw callback or shows its pending state
