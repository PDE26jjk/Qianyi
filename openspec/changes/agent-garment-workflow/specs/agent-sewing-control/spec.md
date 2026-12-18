## ADDED Requirements

### Requirement: Author directed paths in one operation

In addition to existing edge and click-based commands the surface SHALL create, batch-create, replace, reorder, reverse, measure and inspect seams with two directed sides. Each side SHALL identify one pattern instance and a nonempty ordered sequence of spans. Each span SHALL name an outline or internal path and directed start and end edges and fractions in [0,1] of edge arc length. The surface MUST reject path mismatches or wrapping on open paths. It SHALL use the existing proportional section matcher.

#### Scenario: Different breaks on the two sides

- **WHEN** the two sides change edges at different length fractions and one traverses in reverse
- **THEN** the readback retains both original breaks and direction and the physical pairs agree with the editor's ordered sampling

#### Scenario: A pocket sewn to a mirrored instance

- **WHEN** a pocket boundary is connected to an internal rail on a mirror
- **THEN** the reported owner is that instance, with unambiguous internal path identity and the requested endpoints

#### Scenario: Invalid span

- **WHEN** the last run references another pattern on the same side
- **THEN** the operation refuses the run by index and leaves the previous seam intact
