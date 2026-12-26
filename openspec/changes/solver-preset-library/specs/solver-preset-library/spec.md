## Purpose

Let Blender users reuse solver settings safely across garments while retaining a way back to the current scene.

## ADDED Requirements

### Requirement: Named scene presets
The Solver panel SHALL expose Default, Fast Fitting, Accurate and Polar alongside persistent user snapshots and show Custom when modified.

#### Scenario: Preserve a tuned scene
- **WHEN** a designer saves a named setup, edits values, reopens the file and selects the name
- **THEN** the stored configuration returns and a name collision cannot silently replace the entry

### Requirement: Reversible application
The panel SHALL preserve one previous setup across switches, resets, imports and save/reopen, reject unsafe writes and invalidate stale prepared data.

#### Scenario: Recover a legacy file
- **WHEN** a user switches presets on a scene saved before this feature and restores
- **THEN** previous solver values, custom parameters, wind reference and unset properties return without rewriting the original file

### Requirement: Portable files
The add-on SHALL export versioned JSON, accept its own settings across scenes and still support partial flat numeric imports.

#### Scenario: Bad file
- **WHEN** a file has duplicate keys, invalid values, unresolved required bindings or unsupported format version
- **THEN** no current or previous setting changes

#### Scenario: Transfer
- **WHEN** a user exports a configuration and imports it in another scene
- **THEN** the new scene receives the solver settings without copying meshes, caches or materials
