## Purpose

Enable an agent to place panels, evaluate a garment, recover a fit and revise the same design through documented calls.

## ADDED Requirements

### Requirement: Repeatable placement and recovery

The public surface SHALL support rigid placement, reflected placement and a caller-computed curved pose from material coordinates. Named poses SHALL persist transforms, positions and owner signatures through save and reopen. Restoration SHALL validate the complete set, invalidate the previous binding and require fresh preparation. The report SHALL distinguish restoring geometry from resuming solver history.

#### Scenario: Pressure sweep

- **WHEN** a client restores the same saved fit before each of several pressure trials
- **THEN** each trial begins at the same pose within documented tolerance and a changed mesh requires explicit mapping or a new fit

### Requirement: Compact findings with indexed evidence

The surface SHALL summarize nonfinite vertices, triangle intersections with cloth and colliders, seam gaps, edge strain, pin drift and closure diagnostics, with owner references, units, sample time and adjacency policy. Clients SHALL be able to retrieve the affected indices separately. A volume result SHALL disclose closure and orientation checks. Unavailable checks MUST NOT appear as zero findings.

#### Scenario: A welded seam and a genuine crossing

- **WHEN** adjacent sewn triangles and two unrelated crossing triangles are inspected with welded adjacency enabled
- **THEN** the unrelated crossing is reported with both owners and face indices and the seam neighbours are excluded

### Requirement: Public-only revision workflow

A documented background workflow SHALL create an editable garment with a curved panel, internal seam, mirrored piece and unequal-span seam, place it, fit it against a moving collider, inspect it, reopen it, revise a dimension and fit again using public garment calls. Native Blender operations MAY manage files, rigs and rendering. The workflow MUST NOT access private garment internals or the solver module directly.

#### Scenario: Independent reproduction

- **WHEN** a fresh client follows the shipped instructions with a generated fixture
- **THEN** the second fit retains the intended seam owners, produces inspection results and can be reopened for further editing without local sample assets
