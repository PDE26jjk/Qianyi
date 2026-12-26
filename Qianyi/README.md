# Qianyi

Qianyi (牵衣) is a Blender add-on for garment design and cloth simulation. It
gives a pattern maker a 2D pattern window, a sewing editor, a parameterised
pattern library and a live simulation of the garment on a body, and it drives a
CUDA physics engine for the cloth.

Chinese version of this file: [README.zh-CN.md](README.zh-CN.md).

## The name

*Qianyi* (牵衣) comes from a Chinese *gufeng* song of the same name with
new lyrics set to an existing melody. It also recalls the classical poetic
image of a child tugging at an adult's robes (稚子牵衣).

[Development videos by PDE26jjk](https://space.bilibili.com/8300902) · [Example guide](../README.md#first-session)

## A release ships two repositories together

| Part | What it is | Where |
| --- | --- | --- |
| **Qianyi** (this repository) | The Blender add-on. Blender 5.2+, GPL-3.0-or-later. | <https://github.com/PDE26jjk/Qianyi> |
| **Qianyi_DP** | The simulation and geometry engine: C++20 + CUDA + pybind11, built into a Python extension module for Blender's interpreter. | <https://github.com/PDE26jjk/Qianyi_DP> |

The add-on cannot simulate anything on its own: it builds the mesh payload and
the seam list, and the engine solves them. A release therefore pins an add-on
version and an engine build together, and both are installed from the same
release.

## Requirements

- The Alpha 3 package targets Windows x64 and Blender 5.2 with CPython 3.13.
  Tested on 5.2.2 LTS. Later releases require a matching engine ABI.
  Install the NVIDIA ZIP directly through **Install from Disk**. It includes the 0.1.0a2 engine.
- On first activation, a background Blender process checks the layout and
  behavior of sparse vertex groups on a disposable mesh. The cached result
  is local to the installation and Blender build. After a build change, use
  **Preferences → Add-ons → Qianyi → Verify Vertex Group Acceleration**.
  Unsupported or mismatched layouts use standard RNA reads. Mesh writes
  use RNA in both cases. See [release checks](../docs/release-checks.md).
- An NVIDIA GPU with a working CUDA driver. The add-on cannot do its work
  without one: the engine is a CUDA program, and it runs not only the simulation
  but also the pattern meshing (point sampling and triangulation), the outline
  self-intersection tests and the sewing helper. A machine without a
  CUDA-capable device cannot mesh or simulate a pattern at all.
- The `Qianyi_DP` module built for the same Python ABI as the Blender you run,
  importable by Blender's Python interpreter.
- No third-party Python packages: the add-on uses only what Blender ships,
  numpy included.

## What the add-on does today

- **Projects** are Blender node trees, so a `.blend` file holds several
  projects, each with its own patterns, sewings and fabrics.
- **Patterns** are drawn with a pen, edited as straight edges, cubic Beziers or
  interpolating splines, and can carry internal lines (open runs, closed loops
  and holes) that are intersected with the outline.
- **[GC Library](../docs/project-library.md)** combines built-in presets with
  multiple named project libraries. Instances have their own parameters.
  Review and trust Python sources before loading them. A source revision
  can update all linked instances in the selected project.
- **Sewings** join ordered spans on two pattern sides. Each span can cross
  several edges and has its own direction. At a gap, both facing endpoints
  meet the corresponding vertex on a continuous partner. A shared vertex
  on both sides produces one stitch.
- **Simulation** supports interactive fitting, animated colliders, fabric
  controls, pressure and wind. Use PDNewton to start. [Segmented recording](../docs/animation-cache.md)
  supports memory or disk storage, playback and checkpoint resume.
- **Pattern UVs**: every pattern mesh carries a `UVMap` layer, seeded from the
  pattern's own space at the scene's UV Scale and carried across a mesh rebuild,
  including the edits a user made in the UV editor. The UV editor's sidebar
  resets it. UVs are per-vertex, so a UV split made by moving a vertex's loops
  does not survive a rebuild.
- **[qyapi](../docs/agent-api.md)** supports direct pattern edits and reusable
  generators. Use [fitting tools](../docs/agent-fitting.md) to inspect a run.
  Cache writes and file operations are outside Blender undo.

### Symmetric editing

Select the piece, open the context menu and choose **Symmetry X**
(top/bottom) or **Symmetry Y** (left/right).
Move onto the canvas to preview the retained half in green. Check the header for affected sewing spans. Click to confirm
or press Esc to cancel. The axis passes through the outer bounds after
applying the displayed rotation. Linked copies share the result.

In edge mode, start **G** on the side to edit when both sides are selected.
The first unambiguous side drives the gesture even if the pointer crosses
the axis. Select all vertices to widen or narrow the panel. In pattern
mode a move still places the entire piece. **Off** preserves all geometry.

The outline must meet the axis at two distinct junctions. Keep fan edits
on one side and disable symmetry before cutting a piece apart. Use **Mirror
Sewing** in sewing mode to create a corresponding seam explicitly. With
automatic mesh rebuilding disabled, rebuild manually or start simulation
to consume pending changes. Finish pending rebuilds before using older
versions of the add-on.

## Roadmap

The list below is where the add-on stands against a production garment-design
tool, by category. `[x]` is shipped, `[ ]` is not. Items marked with a change
name are specified in `openspec/changes/<name>/`.

### 1. Pattern states and physical behaviour

- [x] Collider objects participate in the simulation with their own collision
  layer, and can be re-read every frame.
- [x] Simulate, exclude, freeze as a collider or stiffen a pattern. The
  stiffness multiplier applies to that pattern with its shared fabric.
- [ ] Expose the engine's plasticity freeze and reset as editing commands.
- [ ] A genuinely rigid pattern (rigid-body behaviour rather than a stiffness
  multiplier).
- [ ] Bonding two patterns into one continuous piece without a seam
  (hot-melt / seamless construction).
- [ ] Skiving: thickness tapered along an edge (leather, footwear, heavy
  fabrics).
- [ ] After the first Alpha, store painted Fix and Attach regions in
  [pattern-space textures](../docs/pattern-space-textures.md) that survive
  remeshing. Keep individual pins as point constraints.
- [ ] Use the same texture system for a 2D steam brush with independent
  warp and weft shrinkage or expansion.

### 2. Display and viewport

- [x] Pattern window drawing: outline, internal lines, spline points, seam
  lines, preselection, grain direction and the outline-validity marker.
- [x] Display modes for the pattern window: solid, wireframe, mesh, stress,
  debug — `pattern-states-and-display`.
- [x] Stress and debug vertex colours in the 3D viewport, drawn as an overlay
  over the material Blender renders — `pattern-states-and-display`.
- [x] Seam lines drawn in the 3D viewport between the paired stitch vertices,
  with depth — `pattern-states-and-display`.
- [x] The avatar silhouette projected into the pattern window as an alignment
  guide (a project collection, projected 1:1 with its mesh edges, cached) —
  `pattern-states-and-display`.
- [x] [Smooth strokes, preview width and live measurements](../docs/2d-strokes-and-measurements.md).
  Scroll past the native zoom range for finer editing. Click the extra
  magnification in the header to reset it.
- [x] A per-pattern UV layer on the simulated garment, seeded from pattern space
  and carried across a mesh rebuild — `pattern-uv`.
- [ ] Fabric texture on the simulated garment.

### 3. Pattern geometry tools

- [x] Pen drawing, inserting a vertex or a spline point, move, rotate, scale,
  box select and delete.
- [x] Parametric rectangle (the `square` component), notched pattern, pleated
  pattern and waistband; each rebuilds in place with its sewings remapped.
- [x] Divide an edge chain by arc length, round or chamfer a corner, cut a
  hollow, spread a fan at a pivot and drag curves to reshape them.
- [ ] A generic circle and annulus generator — `pattern-editing-toolkit`.
- [ ] Copy and paste of pattern elements.
- [ ] Body measurements and angle tools beyond the existing 2D dimensions.

### 4. Internal lines

- [x] Draw, delete and re-shape internal lines, including closed loops as
  holes, with the outline intersection and the outside part marked.
- [x] Cut along an internal line, extend or trim its ends to the outline,
  create offset copies from an edge chain and sew to internal lines.
- [ ] Convert an outline run to an internal line in place.

### 5. Pleats and garment-specific commands

- [x] A parameterised pleated pattern component (a rectangle with a folded edge).
- [x] **Entities** edits fold angles on internal lines and seams, and
  shortening on edges and seam sides. [FEM_BW averages the three edge
  inputs](../docs/agent-api.md#folds-and-shortening) for a triangle.
- [x] The supplied knife skirt generates alternating folds, a waistband
  seam and two closing seams. Its optional 3D placement is an initial pose.
- [ ] Dedicated knife/box pleat and gather commands for existing pieces.
- [ ] Darts as one command (mark, fold and close a dart).

### 6. Sewing

To check material-space stitch positions in a fresh Blender session, make
the matching `Qianyi_DP` build importable and run the following from the
repository root. Omit `-- --sweep` to skip the 700 seeded mirror comparisons.

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/check_sewing_pairs.py -- --sweep
```

- [x] One-to-one seams with free start and end positions, spanning several
  consecutive edges, with a colour and a direction taken from the click.
- [x] Seams declared by a generator, remapped by edge label and geometry when
  the pattern is rebuilt.
- [x] Many-to-many seams: several drawn spans per side, matched by proportional
  section mapping. A side may be longer than the one it is sewn to - a puff
  sleeve or binding can use this difference. The ruler displays both
  lengths, their difference and ratio.
- [ ] Per-seam stitch parameters (strength, stitch count) instead of the single
  global sewing stiffness.
- [ ] Seam types other than a straight join: tape, binding and folded edges.

### 7. Patterns, copies and instances

- [x] Instance copies with live linked editing, and mirror copies.
- [ ] Flip a pattern in place (horizontal, vertical, through two points) —
  `pattern-editing-toolkit`.
- [ ] Copy with or without internal lines — `pattern-editing-toolkit`.
- [ ] Copy the seams contained in the copied selection (the double-layer copy),
  while an instance or mirror copy carries none — `pattern-editing-toolkit`.
- [ ] Mirror a pattern or a group about a project axis, rather than about the
  pattern's own anchor.
- [ ] Groups: named collections of patterns that move and hide together.

### 8. Simulation controls and environment

- [x] PDNewton and editable Free / Strict presets, intersection inspection,
  memory diagnostics, spring grabs and the Fold Brush. In PDNewton free
  simulation with Apply on Start, hold Ctrl to invert a stroke. Releasing
  the brush lets cloth settle. Strict protection may stop an unsafe step.
- [x] Comparison solvers depend on the engine build. Alpha 3 lists XPBD,
  VBD, Explicit and NeDO. NeDO requires local weights, excluded from the ZIP.
- [x] Free simulation, simulation driven by the animation timeline, frame-cache
  recording and playback, and PC2 export through a Mesh Cache modifier.
- [x] Gravity, ground contact, collision layers and the pick-and-drag
  interaction in the 3D viewport.
- [x] A simulation HUD in the viewport: the run state, the solver and the frame
  count, and the real-time speed as simulated time over wall-clock time.
- [x] World wind or a chosen Blender Wind object, with gusts and turbulence.
- [x] Per-pattern pressure in Pa, as in the whale and jacket examples.
- [ ] Body management: a reusable avatar list, per-garment body binding and an
  undoable avatar swap.
- [ ] Measurement-driven sizing: a body measurement source that feeds the
  generator parameters (today every parameter is a number the caller supplies).

### 9. Mesh and topology

- [x] Pattern meshes sampled from the boundary at the pattern's granularity through
  the engine's constrained triangulation.
- [ ] Quad or quad-dominant pattern meshes (needs engine support).
- [ ] Mesh density controls in the UI: a finer mesh near seams and edges, a
  coarser one inside a pattern.

### 10. Load, save and interoperability

- [x] Projects live in the blend. Keep external component folders and disk
  caches with the file. Cache overwrites and clears cannot be undone.
- [x] Native [garment-v1](../docs/garment-v1.md) data for supported fields.
  Proprietary garment project import is outside this Alpha workflow.
- [x] Scene capture (`scene.json` + `scene.npz`) for reproducing a scene
  outside Blender.
- [ ] Pattern and seam export to an interchange format (OBJ, DXF, AAMA/ASTM,
  glTF or FBX) so a pattern can be drafted elsewhere.
- [ ] Fabric and pattern-library import/export (a shared material and component
  library rather than one per project).
- [ ] A documented capture -> replay -> compare round trip.

### 11. Scripting and automation

- [x] [qyapi](../docs/agent-api.md) project, pattern, seam, generator and
  simulation operations with discovery, transactions and undo for edits.
- [x] A pattern-component API that builds a pattern without touching the scene, so
  a component can be written and checked before it is placed.
- [ ] A capture/replay comparison report for regression work.
- [ ] Optional: an MCP layer over `qyapi` for external agents.

### 12. Quality, tests and documentation

- [x] CPU-only unit tests for the pattern library
  (`python Qianyi/patternlib/tests/run_tests.py`, numpy only, no Blender).
- [x] Outline self-intersection checking, and the sewing direction and crossing
  probes recorded in the OpenSpec changes.
- [x] [Release checklist](../docs/release-checks.md) with editor, weight,
  animation and rendering probes.
- [ ] Expand interactive coverage across Blender releases and GPU drivers.

## Development

- Pattern library tests, with no Blender and no engine:

  ```bash
  python Qianyi/patternlib/tests/run_tests.py
  ```

- The pattern editor's render core, with no Blender and no engine:

  ```bash
  python -m unittest tools.test_render_core
  ```

- Environment switches for a session - the renderer path, the status-bar frame
  time and the console level:
  [docs/environment-switches.md](../docs/environment-switches.md).

- What has to pass before a release:
  [docs/release-checks.md](../docs/release-checks.md).

- Translations: the table in `Qianyi/m17n.py` follows the format of MMD Tools'
  `m17n.py`; `python tools/extract_ui_strings.py --write` regenerates it and
  `--missing` lists the strings that have no translation yet.

- The design work is tracked with OpenSpec:

  ```bash
  openspec list
  openspec status --change pattern-states-and-display
  openspec validate pattern-states-and-display --strict
  ```

- Conventions: code comments and committed public files are written in
  English; numeric work uses numpy vector operations rather than Python loops;
  no third-party Python dependency is added; machine-specific paths and local
  build output never appear in committed files.

## Credits

- The [built-in garment presets](patternlib/components/garmentcode/__init__.py)
  port selected components of [GarmentCode](https://github.com/maria-korosteleva/GarmentCode)
  by Maria Korosteleva and Olga Sorkine-Hornung. See the
  [SIGGRAPH Asia 2023 paper](https://igl.ethz.ch/projects/garmentcode/).
- For point placement, triangulation and cloth physics, see the engine's
  [method-to-code guide](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/algorithm-references.md)
  and [BibTeX](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/references.bib).

- The editor's operator and gizmo structure follows
  [CAD_Sketcher](https://github.com/hlorus/CAD_Sketcher).
- The translation setup follows
  [MMD_Tools](https://github.com/MMD-Blender/blender_mmd_tools).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The release includes matching source. Demo scenes are distributed separately.
