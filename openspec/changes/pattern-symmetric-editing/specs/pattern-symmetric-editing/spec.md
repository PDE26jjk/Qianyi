## Purpose

Let a pattern maker edit either half of a complete pattern and see one continuous, symmetric result with predictable sewing and mesh updates.

## ADDED Requirements

### Requirement: Two editor axis choices

The editor SHALL offer only X and Y as symmetry axes. Activation SHALL first apply the selected pattern's displayed rotation to its geometry and reset its rotation to zero, preserving the displayed geometry during this step. The axis SHALL pass through the midpoint of the displayed outer contour's 2D bounds, including curved extents. The editor SHALL show the axis and the half under the canvas cursor before committing. It MUST NOT require picking an axis edge or two points.

#### Scenario: Vertical centerline on an offset pattern

- **WHEN** the displayed outline spans x = 40 to 240 mm, its anchor is elsewhere and the user chooses Y
- **THEN** the axis is x = 140 mm and retaining x = 80 mm produces its counterpart at x = 200 mm with unchanged y
- **AND** internal construction lines outside the outline do not shift the centerline

#### Scenario: Horizontal centerline after rotation

- **WHEN** a rotated pattern spans y = -20 to 100 mm in the editor and the user chooses X
- **THEN** its active rotation becomes zero, the axis is y = 40 mm and a retained point at y = 90 mm produces a counterpart at y = -10 mm with unchanged x
- **AND** the displayed location of the retained side is unchanged

#### Scenario: Preview and cancel

- **WHEN** the user switches the cursor between sides before confirming activation and then cancels
- **THEN** the preview shows which side would be replaced and any affected seam spans, and no geometry, rotation, selection or pending mesh state changes

### Requirement: Full geometry with one directed boundary

A symmetric pattern SHALL store both halves as one complete editable Sketch. Its outer contour SHALL be one counter-clockwise loop with two shared axis junctions. The two halves SHALL meet without a center seam, duplicate center vertices or duplicate fabric. The symmetry axis SHALL stay fixed in the pattern during shape edits and follow subsequent placement.

#### Scenario: Mirror a curved contour

- **WHEN** the retained outer path is A to B to C to D, with A and D on the axis
- **THEN** the return path runs from D through the images of C and B to A, with reflected curves traversed in reverse, including their handle types and spline control order
- **AND** the complete contour has a positive signed area in authored coordinates and a single continuous mesh after rebuilding

#### Scenario: Unusable centerline

- **WHEN** the line overlaps a contour segment, yields more than two crossings, or fails to separate two usable halves
- **THEN** activation identifies the problem and leaves the original pattern, its instances and its references unchanged

#### Scenario: Disable and reopen

- **WHEN** a symmetric piece is moved or rotated as a whole, saved and reopened
- **THEN** it retains both halves and the same symmetry line relative to the piece
- **AND** disabling symmetry preserves that geometry and permits subsequent independent edits to either half

### Requirement: The cursor chooses the driving half

The editor SHALL evaluate an edit on one half and derive the other from that result. For selected counterparts the driving half SHALL be the side of the cursor in the initiating 2D view at gesture start. It SHALL remain fixed until confirmation or cancellation. The editor MUST NOT average opposite displacements or replay the same operation on the derived half.

#### Scenario: Full selection widens or narrows a panel

- **WHEN** all vertices are selected on a Y-symmetric piece and G starts on the right with a displacement of (+10, +4) mm
- **THEN** off-axis right vertices move (+10, +4) mm and left vertices move (-10, +4) mm exactly once
- **AND** junctions move (0, +4) mm
- **AND** the same displacement starting on the left narrows the panel by 20 mm when the geometry permits it

#### Scenario: Ambiguous or moving cursor

- **WHEN** both halves are selected and the cursor starts exactly on the axis
- **THEN** the preview waits for an unambiguous side before applying a displacement
- **AND** later crossing the axis never silently switches the driver

#### Scenario: Local edits and whole-pattern placement

- **WHEN** a single handle, vertex or edge is edited from either side
- **THEN** its counterpart reflects the candidate change and a smooth center junction retains a tangent perpendicular to the axis
- **AND** translating the entire pattern in pattern mode moves both sides together without changing dimensions

### Requirement: Topology and internal geometry follow one edit

Inserting, dividing, merging, deleting or reshaping an edge SHALL produce the corresponding topology on the other half. The editor SHALL mirror internal lines and holes, including geometry added after activation. A result that cannot be represented symmetrically MUST be refused before either half changes.

#### Scenario: Edge split and center handling

- **WHEN** one side gains an edge point at 30 percent of an off-axis edge
- **THEN** the reversed counterpart gains one point at 70 percent and unrelated edges keep their identities
- **AND** an operation landing on an existing axis junction never creates a duplicate

#### Scenario: Internal geometry crosses or meets the center

- **WHEN** the user draws a line on the centerline, a line crossing it or a closed hole on one side
- **THEN** the centered line appears once, the crossing branches join continuously, and the hole has a reflected counterpart excluded from the rebuilt cloth mesh

#### Scenario: Compound edit cannot be completed

- **WHEN** a corner operation, fan, internal cut or other topology command would leave unsupported branches or broken symmetry
- **THEN** the editor explains the refusal and does not commit a partial edit or silently disable symmetry

### Requirement: References survive reconstruction

The editor SHALL preserve identities of surviving elements and remap affected sewing positions and directions by topology. It SHALL report lost spans, retain the surviving spans in order and mark an empty side incomplete. Mirrored seam creation SHALL be separately requested and SHALL refuse ambiguous or duplicate partners.

#### Scenario: A mirrored armhole carries a seam

- **WHEN** reshaping the driving side leaves the opposite armhole edge intact
- **THEN** its existing sewing remains attached to that edge and no extra seam is created
- **AND** splitting that edge maps each endpoint to the correct child at its corresponding position

#### Scenario: Replaced geometry has no counterpart

- **WHEN** the preview reports a lost span on the discarded half and the user confirms
- **THEN** only the lost span is removed, remaining spans are rematched by length, and an empty side is flagged for repair before simulation

#### Scenario: Explicit symmetric sewing

- **WHEN** the user requests a corresponding seam and both sides have unambiguous reflected targets
- **THEN** the new seam respects the reflected span paths and directed endpoints
- **AND** repeating the action creates no duplicate

### Requirement: Instance, mesh and history consistency

The editor SHALL update each shared Sketch once, respect generated-pattern locks, and retain each instance's independent placement and resolution. Activation, a confirmed edit and deactivation SHALL each be one native undo step. Drawing and picking MUST NOT resample geometry.

#### Scenario: A mirrored instance drives activation

- **WHEN** symmetry is enabled through a rotated mirror instance
- **THEN** the rotation bake does not move any instance in the editor or rotate its dressed shape, UV mapping or physical grain relative to the material
- **AND** the reflected outline is visible on all members using their own transforms
- **AND** if a member is generation-locked the edit is refused for the entire chain

#### Scenario: Manual rebuilding and undo

- **WHEN** the designer edits a symmetric pattern with automatic mesh rebuilding disabled
- **THEN** the complete outline updates in preview, existing meshes remain pending, and drawing or picking triggers no rebuild
- **AND** manual rebuild or simulation preparation consumes the full result and updates affected sewing grids
- **AND** undo and redo restore the corresponding geometry, axis state, sewing references and pending work together
