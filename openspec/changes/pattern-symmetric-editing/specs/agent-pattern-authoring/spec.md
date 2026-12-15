## MODIFIED Requirements

### Requirement: Geometry can be edited point by point

The surface SHALL offer setting a vertex; adding a vertex by splitting an edge
and removing one by merging its two edges; setting an edge's handle position and
handle type; adding and removing a spline point; and adding and removing an
internal line. An edit SHALL leave the outline and the derived mesh in the state
the interactive tools would leave them in, and an edit that would leave an
unusable outline SHALL put the value it changed back before it reports the
refusal. For an enabled symmetric pattern the addressed element or input
geometry SHALL determine the driving side without requiring a viewport. An
ambiguous request SHALL report the missing side and leave the pattern unchanged.

#### Scenario: A vertex is moved

- **WHEN** a vertex is moved and its mesh is regenerated
- **THEN** the new position is in the outline and in the mesh

#### Scenario: An edge is turned into a curve

- **WHEN** an edge's handles are given a position and a non-vector type
- **THEN** the edge reports that kind and its sampled outline follows the curve

#### Scenario: An internal line is added

- **WHEN** an internal line is added from points inside an outline with symmetry disabled
- **THEN** the pattern reports one more internal line and its mesh reflects the cut

#### Scenario: A script edits one side of a symmetric pattern

- **WHEN** a caller moves a vertex or divides an edge on either side of a symmetric pattern without a viewport
- **THEN** the full geometry, sewing remap and mesh readiness match the corresponding interactive edit of that side

#### Scenario: An internal line is added with symmetry enabled

- **WHEN** a caller adds an off-axis internal line entirely on one side
- **THEN** the pattern receives that line and its reflected counterpart in one edit

#### Scenario: Ambiguous input

- **WHEN** a script supplies conflicting changes to both halves without an identifiable driver
- **THEN** the call refuses the operation with a reason before changing geometry or references
