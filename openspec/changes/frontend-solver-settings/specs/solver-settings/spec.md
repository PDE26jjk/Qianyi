## Purpose

Give artists and agents shared garment fitting defaults and let saved scenes carry deliberate tuning across application sessions.

## ADDED Requirements

### Requirement: Versioned fitting defaults

A fresh scene SHALL use PDNewton with PCG. Loading defaults SHALL restore the current scene defaults. The explicit `fitting_v1` overlay SHALL retain the following values and preserve unrelated settings including gravity, floor, contact distances, sewing settings and material properties.

| Field | Value |
| --- | ---: |
| step_h (seconds) | 0.0045 |
| linear_solver_type | 0 |
| pd_iters | 2 |
| pd_first_linear_iters | 20 |
| linear_iters | 6 |
| pcg_levels | 1 |
| pcg_spacing | 6 |
| pcg_min_iters | 8 |
| pcg_weight | 1 |
| pd_step_regularization | 18 |
| friction_radial_blend | 0.20 |
| pd_regularization_speed (m/s) | 0.015 |
| warm_start | 2 |

#### Scenario: Start from a blank scene

- **WHEN** a new scene is inspected or prepared without overrides
- **THEN** it uses five outer iterations, an initial PCG budget of 20 and a subsequent budget of 5, with assembly every other iteration
- **AND** smoothing uses 3 passes, drag follow is 0.1, the speed limit is 1 m/s and creep damping is 50 per second
- **AND** vertex-face and edge-edge contacts use springs with stiffnesses of 0.42 and 0.23, edge-face stiffness is 1, stitch stiffness is 40010 and snap distance is 0.03 m

#### Scenario: Apply fitting on a tuned scene

- **WHEN** an artist selects the fitting preset on a garment with gravity set to zero and custom sewing distances
- **THEN** the fitting fields use the table and gravity and sewing distances are unchanged

### Requirement: Defaults are inherited per field

Every unset managed field SHALL inherit its current frontend default on load. Explicitly stored values SHALL win independently of file age and numeric equality to earlier defaults. A previously custom field promoted to managed status SHALL retain its stored value. Conflicting explicit definitions MUST be identified and resolved before applying the block. Reading and loading SHALL NOT rewrite a file.

#### Scenario: An older scene used implicit iteration counts

- **WHEN** neither iteration count is stored in an old scene
- **THEN** preparation uses the current scene counts without editing the file

#### Scenario: A scene stored selected fields

- **WHEN** a scene explicitly stores 7 outer iterations, 13 linear iterations, a 0.0024 second step and custom warm_start equal to 2, with no first-round setting
- **THEN** those four values survive and the first-round PCG budget inherits 20

#### Scenario: Explicit former defaults

- **WHEN** a scene explicitly stores 5 and 2 as its outer and linear iteration counts
- **THEN** those two values remain 5 and 2 even though they match former defaults

### Requirement: Consistent managed starts

Each managed preparation, panel application, free start and animation start SHALL submit the entire resolved managed block for the chosen solver before binding a new simulation. A failed application MUST prevent using previous settings as a successful start. A live start from a prepared API run SHALL preserve its solver, limits and temporary settings. A standalone UI start SHALL use the scene when automatic application is enabled. Manual external control SHALL remain available and SHALL be identified as externally controlled.

#### Scenario: Reopen in the same process

- **WHEN** one run overrides gravity, first-round budget and regularization and the original file is reopened in that process
- **THEN** a managed scene start sends the same managed values as a fresh process opening the original file

#### Scenario: Start a prepared experiment

- **WHEN** an agent prepares with a shorter step than the scene and starts the live run
- **THEN** the selected run limit drives both engine input and live update timing without changing the saved step

#### Scenario: Application failed

- **WHEN** the engine refuses the parameter block during either UI startup
- **THEN** the user receives the failure and no new simulation starts

#### Scenario: Manual tuning

- **WHEN** automatic application is disabled and the user starts directly from the UI
- **THEN** the frontend preserves manual control and reports that it cannot verify a managed configuration
