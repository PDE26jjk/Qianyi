## ADDED Requirements

### Requirement: Project authoring through the public surface

An agent SHALL list existing libraries and inform the user of the proposed path and purpose before creating a library. If the destination is clear, notification suffices. An ambiguous target SHALL require clarification. Binding, browsing and scaffolding MUST NOT implicitly create a library.

#### Scenario: New library needed
- **WHEN** no suitable existing library is available and the destination is clear
- **THEN** the agent announces where and why before the first filesystem write, then creates the library explicitly and receives its stable ID

### Requirement: Qualified component operations

The public API SHALL expose project library binding, its status, explicit project selection, non-overwriting component scaffolding and qualified discovery. It SHALL retain the current no-argument global reload behavior. Headless and interactive execution SHALL use the same resolution and validation rules.

#### Scenario: Agent creates a component
- **WHEN** an agent uses the documented interface to associate a writable folder, create a template, edit the component and build it
- **THEN** it can obtain the paths, schema, named panels, fold lines, directed seam runs and validation results without creating any live patterns
- **AND** another scaffold request at the same location leaves the existing files intact

#### Scenario: Unspecified target
- **WHEN** a project-library write cannot identify one project
- **THEN** it lists the candidate projects and performs no write

### Requirement: Preview and apply a source revision

The agent SHALL be able to preview the impact of a revision on all linked generators before publishing. Preview SHALL leave live geometry, simulation and undo unchanged. Application SHALL reject stale previews and return structured results for every affected generator.

#### Scenario: A source update succeeds
- **WHEN** the agent applies a current preview affecting two linked generators
- **THEN** the report provides the old and new revisions, resolved values, changed slots, folds, seams, remaps, pending meshes and simulation readiness per generator

#### Scenario: An intervening edit makes the preview stale
- **WHEN** source, instance membership, values or affected attachments have changed after preview
- **THEN** applying its token reports a conflict, changes nothing and requests a fresh preview
