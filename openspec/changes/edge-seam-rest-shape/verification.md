# Edge and seam rest shape verification

Checked in Blender 5.2.2 with the installed CPython 3.13 PDNewton development extension. Fixtures used new scenes only. No engine code or binaries were changed. The companion Python capture loader accepts optional edge arrays and rejects invalid lengths, nonfinite values and nonpositive rest-length factors.

## Regression checks

Run each Blender command from the add-on root in an independent process.

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/probe_rest_shape.py
blender -b --factory-startup --python-exit-code 1 --python tools/check_sewing_pairs.py -- --sweep
blender -b --factory-startup --python-exit-code 1 --python tools/probe_solver_settings.py
blender -b --factory-startup --python-exit-code 1 --python tools/probe_agent_garment.py
```

- Verified a neutral run omits both arrays. Existing API probes passed 70 normal and 14 blank checks. The sewing suite passed 13 tests and 700 additional mirrored grids. The pattern library passed 24 component and 4 native garment tests. The moving cuff retained its 106 and 118 closed pairs.
- In the two-panel regression, side A had 258 local edges. Five edges represented the first half of the internal path. Eight boundary edges represented the seam, followed by eight seam hinges after the 516 mesh slots. The first hinge of a minimal two-triangle seam occupied slot 6. The full internal line mapped to 10 edges, then 18 after remeshing. The seam mapped to 8 and then 14. Material positions were checked independently of the lookup.
- The multi-span comparison covered two disjoint intervals with opposite directions. Further manual probes matched 17 curved boundary edges, 20 hole edges and 15 clipped interior edges, including a cold reload. A mirrored seam preserved both side adjustments and matched signed targets on 20 boundary segments.
- Verified shared edits, detachment including remapped seam endpoints, division, incompatible merge refusal, symmetry propagation, deletion reporting, exclusion, invalidation of old bindings and protection of deferred results. A separate interactive Blender process checked actual layout callbacks and one undo/redo of a multi-selection edit.
- Captured objects retain their existing edge, triangle, vertex, pose, normal and pin fields. The new optional float32 arrays follow local mesh edge order. A standalone Python replay of two adjacent panels matched all 525 bend records exactly at initialization. Maximum coordinate difference after one step was about 0.000015 mm. A deliberately coincident placement in a separate check differed by about 0.20 mm after one update. Initial input equality does not guarantee deterministic contact trajectories.

## Fold orientation

The engine sorts hinge endpoints by vertex index and orients cloth triangles in the material XY plane. For an interior edge the first apex is on its left. The engine's positive dihedral bends that apex toward negative Z. For a seam the first apex comes from the A edge's incident face and can be on either side. The frontend uses the sign of the material cross product and object determinant to convert a positive front-facing fold to engine radians. It refuses side-A hinges shared with an unrequested internal fold. A boundary can be used as side A with an internal host on B.

Both GN and AOGS were checked with signed targets of ±0.6 rad, positive and reflected transforms, and an internal hinge or either incident half as seam A. The 24 cases matched initial angle values and expected relative apex displacement after 25 updates at 1 ms, bending stiffness 0.01 and contact query radius 2 mm. IBM has no rest-angle argument. A nonzero fold with IBM is rejected before binding.

## Shortening measurements

### Isolated equilateral triangle

A 50 mm equilateral triangle floats without gravity or ground. Only edge 0–1 receives a nonzero value. Measurements after 250 updates of 1 ms are in millimetres.

| Authored shortening | Spring target edge | Spring other edges | FEM_BW target edge | FEM_BW other edges |
| --- | ---: | ---: | ---: | ---: |
| absent or zero | 50 | 50 | 50 | 50 |
| 10% | 45 | 50 | 48.333 | 48.333 |
| −10% | 55 | 50 | 51.667 | 51.667 |
| 30% | 35 | 50 | 45 | 45 |

The existing FEM_BW path scales the full triangle rest matrix by
`1 + (compress0 + compress1 + compress2) / 3`. This is isotropic. Even an unconstrained triangle loses the direction of a single-edge request. Scaling the frontend value by three would shorten the two unrelated edges as well.

### Regular grid

A flat 200 × 100 mm panel with the same diagonal in each cell, 150 g/m², unit stretch and bending multipliers, zero gravity, no ground, 1 ms steps, 4 outer rounds, 20 initial and 9 subsequent PCG iterations, velocity damping 35/s. Only the bottom edge has 10% shortening. The table shows measured shortening at 350 updates. Negative values mean extension. Transverse measurements use the first row of perpendicular edges.

| Grid spacing | Spring bottom | Spring transverse | FEM_BW bottom | FEM_BW transverse |
| --- | ---: | ---: | ---: | ---: |
| 20 mm | 6.88% | −0.06% | 1.51% | 1.68% |
| 10 mm | 4.88% | −0.04% | 1.01% | 1.70% |
| 5 mm | 3.20% | −0.03% | 0.63% | 1.71% |

### Qianyi sampled panel

The same outline and affected side were generated through `patterns.create` at 10 mm spacing, using the default fabric. The starting pose was restored before every run. Measurements sum the 3D lengths of all boundary segments. The adjacent band contains all edges with exactly one endpoint on the selected side, including diagonals. These samples are time-specific as a free sheet can buckle.

| Model | Input | Bottom at 100 steps | At 350 | At 700 | Adjacent band change at 350 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spring | 0% | 200.00 | 200.00 | 200.00 | 0.00% |
| Spring | 10% | 190.13 | 190.13 | 185.41 | +0.05% |
| Spring | 30% | 150.49 | 150.01 | 149.66 | +0.23% |
| FEM_BW | 0% | 200.00 | 200.00 | 200.00 | 0.00% |
| FEM_BW | 10% | 197.99 | 197.99 | 197.99 | −1.42% |
| FEM_BW | 30% | 193.51 | 188.19 | 187.96 | −4.88% |
| FEM_BW | −10% | 201.88 | 201.88 | 202.71 | +1.34% |

Increasing to 10 outer rounds with PCG budgets 40 then 30 still measured 197.9881 mm at 350 steps for 10% FEM_BW shortening. The current limit cannot be resolved by simply raising the iteration budget.

## Backend recommendation

Keep the current uniform rest-metric scaling available for area shrinkage. For a gathered seam or elastic tape, test a separate one-dimensional elastic energy along its actual mesh edges. Give each segment rest length L0 times (1 − shortening) and scale stiffness with inverse rest length for fixed axial rigidity. Add the matching gradient and positive-semidefinite tangent to PDNewton. Apply the input once, without simultaneously feeding the old triangle average. Keep material mass and grain independent. Compare line length, transverse strain, force and runtime over the three resolutions and an actual two-sided seam before selecting defaults. For manufacturing-style anisotropic rest metrics, an alternative is reconstructing a valid metric from three requested edge lengths with explicit handling of infeasible triangles. These are follow-up experiments, not changes in this implementation.
