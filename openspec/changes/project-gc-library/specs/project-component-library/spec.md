## Purpose

Keep a garment's procedural sources portable and isolated from other Qianyi projects in the same Blender process.

## ADDED Requirements

### Requirement: Project folder resolution and isolation

One .blend SHALL support multiple named component libraries independent of global preferences. Each project SHALL bind by persistent library ID. Bindings SHALL survive save and reopen, support relative paths and keep references distinct across projects and origins.

#### Scenario: Duplicate component names in one document
- **WHEN** a project uses two libraries containing the same component ID and the library order changes
- **THEN** both qualified entries remain available and reloading one updates only its own linked instances in the named project

#### Scenario: The project moves with its library
- **WHEN** a saved project and its relative component directory move together
- **THEN** the resolved paths point inside the moved directory and original global preferences are unchanged

#### Scenario: Two trees share an ID
- **WHEN** two projects load different definitions with the same component ID, also used by a built-in generator
- **THEN** each bound generator retains its own definition and ambiguous new references report the available qualified choices

#### Scenario: Save As or no base directory
- **WHEN** an unsaved file has no path base
- **THEN** the binding requires an explicit absolute directory or a saved document
- **AND** later Save As retains the resolved directory unless explicitly relinked

### Requirement: Controlled source activation

Project discovery SHALL use a declarative index with root-contained file references. Loading a document, drawing UI or reading its index MUST NOT execute supplied Python. Execution SHALL require local trust independent of project data. Missing or untrusted code SHALL leave saved geometry and parameters readable.

#### Scenario: A received file requests execution
- **WHEN** a project declares itself trusted or references an entry outside its root
- **THEN** local approval is still required for execution and escaping paths are rejected even in an approved root

#### Scenario: An authoring folder is unavailable
- **WHEN** a saved source cannot be resolved
- **THEN** the component shows its unavailable status and offers relink or detach without substituting another source or discarding the garment

### Requirement: Applied and pending revisions

The project SHALL distinguish the last applied revision from disk content including declared dependencies. Discovery MUST NOT publish a changed revision.

#### Scenario: Disk changes before explicit reload
- **WHEN** an agent saves a same-size source edit or modifies a declared helper
- **THEN** a refresh reports the pending revision and linked generators keep their applied revision until a successful project update
