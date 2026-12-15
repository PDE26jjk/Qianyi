## 1. State and placement

- [x] 1.1 Store symmetry state, axis and offset on the complete Sketch. Verify that an existing file opens with symmetry off and that disabling symmetry preserves every edge.
- [x] 1.2 Compute the editor-space outer bounds including curves. Verify X and Y against the numeric examples in the spec with a displaced anchor and an extended internal line.
- [x] 1.3 Plan the rotation bake and compensate every other instance. Compare displayed vertices, handles and spline points before and after a pure bake on a rotated mirror and an ordinary sibling.
- [x] 1.4 Carry the material coordinate change through immediate and deferred rebuilding. Check physical grain, user UVs and a draped pose across a pure bake, a pending scale and save/reopen.

## 2. Single-sided reconstruction

- [x] 2.1 Collect and classify axis intersections without writing. Verify corner hits and curve splits, including refusal of tangent, overlapping and multiple-crossing outlines with no mutation.
- [x] 2.2 Build the complete counter-clockwise loop with two shared junctions. Verify positive area, reflected edge order, swapped handle roles, reversed spline controls and no zero-length center edges.
- [x] 2.3 Derive temporary counterpart indices from the ordered boundary. Check involution, both fixed junctions, a rotated starting index and vertex pools containing internal points.
- [x] 2.4 Retain the identities of unchanged elements and record split, merge and deletion correspondence. Verify untouched edge IDs survive repeated reshaping and a split at 30 percent maps to 70 percent on the opposite edge.
- [x] 2.5 Reflect internal lines and holes. Check a centered line, an off-axis pocket, an axis-crossing curve and a through-hole for continuity, multiplicity and correct mesh exclusion.

## 3. Interactive and script edits

- [x] 3.1 Offer X and Y activation and a separate disable action. Verify the canvas preview identifies the kept side, axis and impacted seams, and that cancelling and generator refusals leave the whole chain untouched.
- [x] 3.2 Latch the canvas driver and normalize selections once per gesture. Verify full selection with G from either side, an axis start, cursor crossover and a mirrored instance. Check that whole-piece placement stays independent.
- [x] 3.3 Route point, edge and handle edits through one candidate and reflected preview. Verify both halves update while dragging and center points and smooth tangents obey the axis.
- [x] 3.4 Route topology edits through the same reconstruction step. Verify insertion, divide, join, delete, corner and fan edits. Verify cuts and other operations with unsupported results report the reason and preserve the original.
- [x] 3.5 Use the same rules for existing script writes. Compare a headless point edit, edge split and internal-line addition with the corresponding interactive results and verify conflicting inputs fail atomically.

## 4. Sewing and integration

- [x] 4.1 Remap spans using the pre-edit topology and directed edge parameters. Check a reversed span across a split, a lost span in a multi-span seam and the warning on an empty side.
- [x] 4.2 Provide a separate action for mirrored sewing. Verify that geometry editing alone creates no seams, and that the action handles reflected directions, rejects ambiguous targets and prevents duplicates.
- [x] 4.3 Commit through native undo and the existing mesh policy. Verify one write per Sketch, one undo step, no sampling on hover or draw, and correct connected mesh updates in automatic and manual modes.
- [x] 4.4 Exercise a complete bodice through activation, edits from both sides, save/reopen, undo/redo, simulation preparation and disabling symmetry. Inspect the mesh and stitch indices for one continuous panel without a center seam.
- [x] 4.5 Document axis names, the cursor rule, compatibility limits and script behavior in the add-on references. Check that the examples agree with the implemented controls and outcomes.
