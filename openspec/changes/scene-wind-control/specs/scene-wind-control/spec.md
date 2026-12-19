## Purpose

Control PDNewton airflow from the scene, an agent or one animated Blender Wind object with visible units and predictable switching.

## ADDED Requirements

### Requirement: Explicit wind source

Qianyi SHALL offer Off, Manual and Blender Wind in the 3D simulation controls and public API. New scenes SHALL default to Off. Off MUST clear all base velocity components and turbulence on managed application. An old file with recognized custom wind keys SHALL retain its authored values and report their origin. Manually supplied velocities SHALL use world-space metres per second.

#### Scenario: Switch scenes

- **WHEN** an enabled run with turbulence is followed by a managed run in a blank scene
- **THEN** the latter receives zero airflow and turbulence even in the same process

#### Scenario: Independent pressure

- **WHEN** wind is disabled on a garment with panel pressure
- **THEN** pressure remains in effect with its original sign and magnitude

### Requirement: Evaluated Blender Wind direction

Blender Wind mode SHALL use one explicitly selected Wind object, its evaluated local positive Z direction in world space, signed strength and a visible scale in metres per second per strength unit. The result SHALL be a global vector. The UI and API SHALL disclose unsupported local falloff, shielding and field noise. A missing or invalid binding MUST prevent stale wind from continuing.

#### Scenario: Animate the source

- **WHEN** a Wind object with strength 3 and scale 2 rotates from positive Z to positive X
- **THEN** the effective velocity changes from (0, 0, 6) to (6, 0, 0) m/s at the corresponding frame samples and negative strength reverses it

#### Scenario: Remove the source

- **WHEN** the selected object is deleted or loses its Wind field
- **THEN** the run stops safely with a source error and no unrelated object is silently substituted

### Requirement: Reproducible dynamic updates

The public controls SHALL expose backend gust, turbulence, density, drag and lift settings with names, limits, units and defaults. A wind-only update SHALL take effect at an identified update boundary without rebinding the garment. Readback SHALL distinguish authored state from the last submitted sample. Explicit persistence SHALL retain source and settings in the scene. Capture SHALL include the resolved sample, time and source metadata.

#### Scenario: Scripted gust sequence

- **WHEN** a stepped run changes direction twice, then disables wind
- **THEN** the same binding and garment pose continue, changes start at the requested boundaries and the next update has no residual wind

#### Scenario: Reload a saved source

- **WHEN** an artist saves a Wind binding, renames the source and reopens the scene
- **THEN** the link resolves to that object and the same evaluated frame and settings yield the same submitted vector within float precision
