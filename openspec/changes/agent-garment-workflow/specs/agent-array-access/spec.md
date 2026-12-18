## Purpose

Give numerical clients checked access to the sampled garment without exposing mutable Blender or solver buffers.

## ADDED Requirements

### Requirement: Owned field-selected mesh data

The data layer SHALL provide single, batch and scene reads with selectable fields, owner references, pending state, geometry revision and ordered mesh signature. It SHALL expose material XY in mm, current and rest XYZ in m, UV, normals, triangles, edges, boundary indices, adjacency and local-to-world transforms. Coordinate arrays SHALL default to contiguous float32, indices to int32 and transforms to float64. Reads MUST NOT trigger an implicit mesh rebuild.

#### Scenario: Independent copies

- **WHEN** a caller edits a returned world coordinate array and reads again
- **THEN** the original pose is unchanged, and requesting only positions omits faces and UVs

### Requirement: Guarded writes preserve material geometry

Explicit single and batch writes SHALL accept pose, world transform, per-vertex UV and dense or sparse fixed and attachment weights. They MUST validate owner, current signature, pending state, shape, bounds, finite values, space and active run before mutation. Pose writes MUST preserve material geometry. Failed batches SHALL leave all members unchanged.

#### Scenario: Equal count, different order

- **WHEN** the last member of a batch has a stale signature despite a matching vertex count
- **THEN** the error identifies the member, no other member is updated and a fresh read or transfer is suggested

#### Scenario: Mirrored pose

- **WHEN** a world-space pose is written to a mirrored instance and read back
- **THEN** positions agree within the documented tolerance with no second reflection or change to rest coordinates

### Requirement: Ordered sewing and virtual welding

The surface SHALL return local vertex pairs, owners and signatures, ordered section and span provenance, side lengths and normalized distances. It SHALL expose connected groups and a virtual weld map without changing meshes. It MUST distinguish authored seams, active seams and observed physical closure. If physical closure is unavailable it SHALL say so.

#### Scenario: Excluded and restored pocket

- **WHEN** a pocket flap is excluded and later restored
- **THEN** its designed seam persists, active pairs disappear and return with the correct owners, and the active object table agrees with capture both times

### Requirement: Reusable material mapping

A client SHALL obtain source triangles, barycentric weights, validity and distances for target material points, reuse the mapping for multiple attributes and reject incompatible source signatures. It SHALL distinguish outside points from valid interior points and expose the chosen extrapolation policy.

#### Scenario: Remeshing a curved sleeve

- **WHEN** an agent transfers pose and UV to a denser sleeve and supplies a point outside the source
- **THEN** it can reuse one correspondence, identify the outside point and avoid silently assigning an arbitrary triangle
