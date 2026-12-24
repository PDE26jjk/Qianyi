## Purpose

Verify that a project component can make a wearable pleated construction with editable fold count and genuine simulation inputs.

## ADDED Requirements

### Requirement: Adjustable knife pleats and waistband

The acceptance component SHALL expose integer count N, finished waist W, body drop H and turnback depth D, with lengths in millimetres. It SHALL produce a skirt panel of flat width W + 2ND and height H, a waistband of length W, N alternating pairs of signed internal fold targets and the corresponding waistband and closure seams. Inputs must allow each fold to be resolved at the chosen granularity.

#### Scenario: Count sweep at fixed size
- **WHEN** W is 720 mm, H is 600 mm, D is 10 mm and N changes from 16 to 24 to 32 and back to 16
- **THEN** successive body widths are 1040, 1200, 1360 and 1040 mm with 32, 48, 64 and 32 distinct crease lines
- **AND** the original panel slots, placement and waistband length survive with no stale fold or duplicate seam

#### Scenario: Other controls and invalid combinations
- **WHEN** waist, length or depth changes independently
- **THEN** the resulting dimensions follow the declared formulas
- **AND** an impossible pitch or unresolvable crease spacing reports the cause without publishing a partial group

### Requirement: Pleat-aware physical qualification

Acceptance SHALL use the current PDNewton solver. It SHALL verify the actual sampled waistband correspondence, signed folding and motion of the free body at all three counts. The test SHALL record granularity, initial pose, seed, supports, fabric, time step, iterations, duration and final diagnostics. Automatic avatar placement is outside this test.

#### Scenario: One physical repeat
- **WHEN** one repeat and a control with zero fold targets are simulated from the same documented initial pose
- **THEN** the two active creases bend in opposite intended directions with greater signed response than the control
- **AND** the two pleat-mouth points meet their intended waistband station without uniform gathering across the underfold

#### Scenario: Full garment after regeneration
- **WHEN** each of the three closed skirts is prepared and simulated for at least one simulated second with only the waistband supported
- **THEN** all runs finish with finite positions, measurable free-body motion, no broken seam mapping, equal paired sample counts and no zero-length sections
- **AND** each waistband repeat covers its prescribed pitch in order with no unintended gaps, reversed matches or duplicate pairs
- **AND** at least 90 percent of crease pairs have both expected bend signs at mid-height in the final tenth of the run and the final 95th percentile stitch gap is at most one mesh spacing
- **AND** the report includes maximum stitch gap, residual intersections and a view of the final shape for review
