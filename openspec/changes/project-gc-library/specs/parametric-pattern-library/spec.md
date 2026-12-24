## ADDED Requirements

### Requirement: Generated folds and directed seam runs

The Blender-independent component description SHALL support optional named internal paths with signed fold targets in radians and named seams containing ordered, directed runs over stable references. It SHALL validate endpoints, orientation, unique keys, nonzero extent and reference validity before landing. Legacy components SHALL continue to build without the extra fields.

#### Scenario: An ordered seam with gaps
- **WHEN** a generated waistband uses disjoint top-edge spans, including a reversed run
- **THEN** the ordered runs preserve their direction and gaps, and sampling creates no bridge across excluded material

#### Scenario: A fold ends on a seam
- **WHEN** a fold endpoint coincides with a seam subdivision or a boundary vertex
- **THEN** the landed paths share the intended point with no zero-length section and the fold sign is consistent with material orientation

#### Scenario: Invalid reference or duplicate key
- **WHEN** a generated seam refers to a missing edge or a generated fold key repeats
- **THEN** validation identifies the component, output and conflicting reference before mutating a project
