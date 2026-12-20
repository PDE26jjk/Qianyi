# Pattern-space textures for painted cloth properties

**Status** — Design note for a future release after the first Alpha.
This proposal leaves existing files, tools and solver inputs unchanged.

## What should survive a rebuild?

Consider a cuff with a 15 mm wide painted Fix strip, one isolated pin and
a patch of 5% weft shrinkage. Changing the mesh spacing from 10 mm to 5 mm
and back should preserve the strip's location and width, the single pin
and the shrinkage profile. The number of vertices inside the strip can vary.

Today [pattern_mesh.py](../Qianyi/model/pattern_mesh.py) transfers Fix and
Attach vertex groups from the previous mesh. It selects the source corner
with the largest mapping weight and handles isolated pins separately.
Repeated transfers can lose detail once a coarse mesh misses a region.
Keep the original paint in the pattern's 2D material coordinates so every
rebuild samples the same data, even after an intermediate coarse mesh.

## What to store

| Authored property | Persistent representation | Derived simulation data |
| --- | --- | --- |
| Fix region | Scalar mask in [0, 1] | Per-vertex `fixed_vertices` |
| Attach region | Separate scalar mask in [0, 1] | Per-vertex `attached_vertices` |
| Local steam | Signed warp and weft shrinkage channels | Two rest-length factors per triangle |
| Isolated Fix or Attach pin | Material-space point, kind and weight | One matching vertex where possible |
| Elastic edge or seam | Existing line or span reference | Directional line constraint, separate from steam |

Each texture stores numeric values with a neutral default of zero. Save
the channel meaning, format version, origin, orientation and millimetres
per texel with the data in the project. Allocate layers only when used.
Keep colour management out of sampling. Red and blue are display colours.

Use a stable pattern-local mapping independent of the editable render
`UVMap`, viewport zoom, world placement and mesh indices. Growing a pattern
extends the covered area with neutral values. Stretching an image to fit
the new bounding box would move existing paint. Clip sampling to the
current outline and holes. Transform the mapping with any baked change of
material basis. Decide how to transport paint through non-rigid pattern
edits, cuts and joins before enabling those workflows.

## Painting and sampling

1. Paint in 2D with a physical radius, strength, falloff and erase mode.
   A later 3D brush can map a triangle hit back to its material coordinates
   using barycentric weights. An agent can write the same layers using a
   region or a sampled array. One stroke should be one undo operation.
2. Keep layers independent of mesh density. Rebuild derived arrays after
   a remesh or relevant layer edit, before simulation preparation. Painting
   alone needs no retriangulation. Save and reopen the original layers.
3. Sample masks at material vertices. Preserve the current pin activation
   and overlap rules. Avoid turning a faint filtering halo into new hard
   pins. Resolve point pins separately and report missing or conflicting
   targets. A sub-grid patch may have no sample on a coarse mesh.
4. Sample steam over each material triangle, using area averaging where
   the brush varies appreciably across a face. Recompute from the original
   rest shape on every preparation to avoid accumulating shrinkage.

## Steam and fabric shrinkage

Use positive fractions for shrinkage and negative fractions for expansion.
For each grain direction, combine an optional uniform fabric or pattern
value with the painted value as independent length factors.

```text
factor = (1 - uniform_shrinkage) * (1 - painted_shrinkage)
```

Reject non-finite or non-positive factors. A 5% weft-only stroke gives a
100 mm free weft segment a 95 mm target while leaving the warp target
unchanged. Seams, contact and adjacent material affect the measured drape.
Keep the paper outline, stitch sampling and fabric mass unchanged.

For FEM_BW, apply the two factors along the material grain axes of the
triangle rest matrix before deriving its inverse. Verify the basis and
axis order with a rotated-grain sample. This requires future engine support.
The current edge `compress` path averages three edge values into one
isotropic factor, as shown in the [shortening measurements](../openspec/changes/edge-seam-rest-shape/verification.md#shortening-measurements).
Keep elastic lines independent to avoid applying the same shortening twice.

## Compatibility and rollout

- Start with opt-in Fix and Attach layers. Existing vertex groups continue
  to work until explicit conversion. During conversion, separate isolated
  pins before rasterising connected regions and preview the result. Keep
  the original groups recoverable. Define how direct Blender weight edits
  are imported so a rebuild cannot silently overwrite them.
- Preserve per-instance pin edits when patterns share geometry. Make layer
  sharing and symmetry explicit. A mirrored stroke should respect the
  destination grain direction. Cross-seam painting can follow later.
- Add uniform shrinkage and the two-channel steam input, then the 2D brush.
  Keep texture storage in the add-on. Capture the sampled arrays for
  standalone solver replay without requiring Blender image data.

## Acceptance checks for a future implementation

- Repeat the cuff example through fine, coarse and fine meshes. Compare
  samples at the same material locations against a direct fine rebuild.
- Move the panel, edit its render UVs, bake rotation, mirror, save, reopen
  and undo a stroke. Check layer placement, holes and isolated pin counts.
- Check that zero layers reproduce the legacy result. Test warp-only and
  weft-only strokes at 0 and 90 degrees and verify repeated preparation
  leaves the target lengths unchanged.
