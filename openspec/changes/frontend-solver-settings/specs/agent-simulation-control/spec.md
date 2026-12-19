## MODIFIED Requirements

### Requirement: Solver parameters are an explicit input

The solver name and managed parameters SHALL resolve from the current scene with optional named preset and caller overrides. Explicit solver and parameter choices SHALL take precedence over the preset and scene. The surface SHALL report the sources and submit every managed value for the selected solver. Omission and an empty parameter dictionary SHALL be equivalent. Preparation MUST NOT persist temporary choices. Unknown public keys, incompatible presets, invalid types, non-finite or out-of-range values and conflicting step inputs MUST fail with a structured error before the engine or scene is modified.

#### Scenario: Parameters passed by the caller win

- **WHEN** a caller passes a parameter block to preparation while the scene panel holds different values
- **THEN** the engine runs with the caller's values and the summary says the caller supplied them

#### Scenario: Partial and empty overrides

- **WHEN** a run overlays gravity alone and a subsequent run passes an empty dictionary
- **THEN** the first run preserves other scene settings and the second restores scene gravity and the complete managed block

#### Scenario: A preset with a temporary override

- **WHEN** an agent prepares with fitting_v1 and a subsequent linear budget of 9
- **THEN** the first budget is 20, the next is 9 and neither value is written to the scene

#### Scenario: Invalid request

- **WHEN** a caller supplies a misspelled key, a fractional iteration count, a misplaced solver name or inconsistent step arguments
- **THEN** the error identifies the problematic input and the previous valid binding and scene remain unchanged

## ADDED Requirements

### Requirement: Public solver discovery and run reports

The script surface SHALL expose JSON-safe `sim.parameter_schema()`, `sim.presets()` and `sim.parameters(source="scene"|"run")` via normal discovery. The schema SHALL list the curated frontend fields, types, units where applicable, ranges or choices, frontend defaults, solver applicability and preparation needs. Presets SHALL provide versioned names and expanded values. A managed run report SHALL include its identity, solver, submitted managed values, parameter sources, comparable configuration identifier and differences from the scene. Reports MUST distinguish frontend submissions from engine readback and disclose known unmanaged inputs. No managed run SHALL be fabricated after load or invalidation.

#### Scenario: Inspect without private access

- **WHEN** an agent uses public discovery before preparing
- **THEN** it can enumerate managed names and presets, query scene settings and receive a structured unavailable error for a run query

#### Scenario: Inspect a temporary run

- **WHEN** an agent changes one managed value for a run
- **THEN** its snapshot shows the changed value, its origin and the scene difference, and modifying the returned data cannot change the run

### Requirement: Explicit scene configuration

`sim.configure` SHALL validate and persist explicit choices or the complete managed snapshot of a current run in scene data. It SHALL return actual stored values and changes without saving a file or starting a simulation. An invalid or stale run identity, mixed snapshot and override modes, unsafe active writes and unsynchronized results MUST fail without partial scene changes. A successful edit SHALL follow the existing undo contract. Previously bound work with incompatible settings MUST require fresh preparation.

#### Scenario: Deliver a successful experiment

- **WHEN** an agent persists a synchronized run by ID, saves the scene and reopens it in a new process
- **THEN** a new preparation with no overrides resolves the same managed solver values and configuration identifier

#### Scenario: Refuse stale settings

- **WHEN** an agent tries to persist an old run after another preparation or a file reload
- **THEN** the operation fails and no scene fields are changed
