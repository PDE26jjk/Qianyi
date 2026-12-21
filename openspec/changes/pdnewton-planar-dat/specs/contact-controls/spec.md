## Purpose
Give Blender users and agents the same contact controls and inspection tools.

## ADDED Requirements

### Requirement: Editable recommendations
The panel and public API SHALL allow Free and Strict contact settings to be applied and overridden, keeping unrelated settings and the previous default.

#### Scenario: Override
- **WHEN** an artist selects Strict and adjusts spring stiffness
- **THEN** the next preparation uses the edited value and the actual protection settings remain visible

### Requirement: Independent diagnostics
A separate button and API SHALL inspect simulation mesh intersections. The user SHALL see tracked allocation bytes and shares, plus any blocked motion.

#### Scenario: Check crossings
- **WHEN** a user checks an available mesh
- **THEN** report conflicts or a clean result without advancing the solver or changing the selected preset
