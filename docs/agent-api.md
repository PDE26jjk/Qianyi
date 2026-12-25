# Qianyi agent API (`qyapi`)

The add-on exposes a small script surface so an agent that can run a Python
statement inside Blender can drive the simulation without knowing the add-on's
internals. This file mirrors what the module itself documents: a client that can
only run Python can read the same text with `print(qyapi.help())` and
`qyapi.help("<topic>")`.

## Choose how to make a pattern

A request to make a pattern can mean drawing a new piece, altering an existing
piece or building a reusable generator. Start with `qyapi.state()` and
`qyapi.patterns.list(project=...)`. Use the user's target and requested result
to choose the workflow. A dimension or a pleat count alone is not a request
for a component library.

| User intent | Action |
| --- | --- |
| "Add a 120 × 80 mm pocket" | Create an ordinary editable panel with `patterns.create` or `patterns.create_from_spec`. Use `patterns.create_many` for a batch. Add lines and seams as requested. |
| "Make this pocket 20 mm deeper" | Inspect `patterns.get` and `patterns.export_spec`. Check the shared sketch, mirrors, symmetry and attached seams. Edit the named piece in place with `patterns.set_point`, `patterns.update_spec` for unchanged topology, or a suitable editing operation. Preserve existing placement, material and compatible attachments. |
| "Let me change the pleat count later" | Look for a suitable existing generator or component. Use `generators.set_params` for one instance. For a reusable definition follow [GC Library](project-library.md). Preview a source revision before updating all linked instances in the target project. |

If the target is unclear and the alternatives would change different pieces or
links, ask which result the user wants. Do not replace a panel, detach a shared
sketch or generator, create a library or change a shared definition just because
the task mentions a pattern. If a parameter cannot express a requested change,
explain the scope of revising the source versus detaching before breaking a link.
Verify the edited outlines and seam correspondence. Offer 3D placement separately
and ask before starting simulation.

## Loading it

```python
import bpy, importlib             # any session where the add-on is registered
addon = next(key for key in bpy.context.preferences.addons.keys()
             if key.split(".")[-1] == "Qianyi")
qyapi = importlib.import_module(addon + ".qyapi")
```

The two lines above work with a viewport and in a background (`-b`) session. The
package name carries the repository the add-on was installed from
(`bl_ext.user_default.Qianyi`, `bl_ext.blender_org.Qianyi`, ...), so the key is
looked up in the preferences rather than written out. A session that loaded the
package by path instead, as a study notebook does, reaches the same module under
the name it loaded - `qmyi.qyapi` there.

There is deliberately no top-level `import qyapi`: publishing that name means
writing into `sys.modules` from the add-on, and Blender reports a top-level
module whose file lives inside an extension as a policy violation.

## Discovery

Start with the [agent fitting guide](agent-fitting.md), the [native garment
format](garment-v1.md) and the [headless cuff example](../tools/agent_cuff.py).
The installed index includes `help("arrays")`, `help("runs")`, `help("solver")`,
`help("garments")` and `help("errors")`. Use the fully qualified call name
as a topic for its current signature. New numeric and editing calls are
listed below.

| Module | Public calls and conventions |
| --- | --- |
| `projects` | `create_fabric` takes existing fabric property names and units. |
| `patterns` | `create_from_spec`, `create_many`, `export_spec` and `update_spec` use native sketches. Updating retains IDs and topology. `rename`, `set_label` and `set_granularity` take a name or reference. |
| `patterns` | `divide`, `corner`, `offset` and `measure` use mm and mm². `fan` uses two material points and radians. `cut` takes a zero-based internal line. `merge` takes connected vertex indices. Detach generated geometry before invoking these tools. |
| `sewings` | `create`, `create_many` and `replace_side` use directed span records. For live edits use a pattern name or reference and the path and edge IDs from `patterns.export_spec`. `reverse` accepts side 1 or 2. `measure` returns lengths in mm, B/A ratio and stitch count after synchronization. |
| `garments` | `validate`, `import_spec`, `export_spec`, `load` and `save` support native v1. Read the report for omissions. |
| `poses` | `save`, `names`, `restore` and `remove` operate on named poses in the working project. |
| `data.geometry` | `read` returns curves and path length. `sample` accepts normalized arc fractions, including descending order. Path 0 is the outline and path 1 is the first internal line. |
| `data.mesh` | `status`, `read`, `read_many`, `scene`, `rebuild`, `write`, `write_many` and `set_vertices_many`. See the guide for batch keys. |
| `data.sewing` | `read`, `read_many` and `weld_map`. Owner order and offsets in the weld map are project-local. |
| `data.constraints` | `read` and `set_weights` expose dense arrays or sparse updates with indices and weights in [0,1]. |
| `data.mapping` | `build` returns a reusable correspondence and `apply` transfers a vertex field or pin mask. |
| `data.simulation` | `register_collider`, `advance`, `read`, `sync` and `discard` use run-specific bindings. Pass `measure_fixed=True` to `advance` for the commanded-versus-actual endpoint error of direct cloth pins in world mm. |
| `data.diagnostics.inspect_fixed_motion` | Check supplied collider and fixed-panel targets for face intersections without advancing a prepared run. See the [fitting guide](agent-fitting.md#check-fixed-faces-before-playback). |
| `sim.inspect` and `data.diagnostics.inspect` | The summary includes `worst_strain` and `worst_gap` with local indices and mesh signatures. Detailed results add per-panel arrays and concatenated indices. See [fitting diagnostics](agent-fitting.md). |

Use `capabilities()` to enumerate live signatures and installed backend fields,
or `help("data.mesh.read")` for one operation. High-level calls keep JSON results.
Only `data` returns owned NumPy arrays. `refs.describe` and `refs.resolve` expose
instance-specific references and current indices. `patterns.set_pressure` takes
pascals. `patterns.set_simulation_state` accepts SIMULATE, FROZEN, STIFFENED
or EXCLUDED. Re-prepare the solver after changing participation or effective stiffness.

| Call | Returns |
| --- | --- |
| `qyapi.help()` | the entry-point index: name, purpose, arguments and their units |
| `qyapi.help(topic)` | one topic: `objects`, `patterns`, `placement`, `units`, `undo`, `not-offered` |
| `qyapi.state()` | a JSON-safe snapshot of the scene |

`qyapi.state()` returns:

```python
{
  "surface": {"module": ..., "version": 1, "background": False},
  "scene": {"name": ..., "file": ..., "frame": ...},
  "active_project": "md1",
  "projects": [{
      "name": "md1", "pattern_count": 2, "sewing_count": 4,
      "fabric_count": 1, "generator_count": 0,
      "patterns": [{
          "name": "Pattern2D_45210", "index": 0,
          "vertices": 14, "edges": 14, "internal_lines": 0,
          "granularity_mm": 5.0, "collision_layer": 0,
          "fabric": "Default Fabric", "mesh_object": "Pattern2D_45210",
          "outline_validity": "unknown", "generated": False}],
  }],
  "simulation": {...},          # the same dict sim.status() returns
}
```

`outline_validity` is the cached answer, and `unknown` is not `valid`: it means
the outline has not been tested since it was last edited. The mesh and the
simulation always test before they use an outline.

## Projects

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.projects.list()` | - | every project with the name it is addressed by, whether it is active, and its counts |
| `qyapi.projects.active()` | - | the project that calls without a project name work on |
| `qyapi.projects.create(name=None, activate=True)` | name | the new project, ready to use |
| `qyapi.projects.activate(name)` | name | the project, now active |
| `qyapi.projects.rename(name, new_name)` | new name | the project under its new name |
| `qyapi.projects.remove(name)` | name | what was removed, and what went with it |
| `qyapi.projects.fabrics(project=None)` | - | every fabric: weight (g/m²), thickness (mm), friction, stretch, bending, colour, and the patterns that wear it |
| `qyapi.projects.fabric(name, project=None)` | fabric name | one fabric, the same fields |
| `qyapi.projects.set_fabric(name, **fields)` | legacy scales or physical coefficients | the fabric, with the stored changes |
| `qyapi.projects.convert_fabric(name, project=None)` | existing fabric | equivalent physical coefficients for the current legacy FEM and bending scales |

A project is addressed by the add-on's own name, which is also the name the
editor's Project panel draws. Creating one by hand is three steps a caller cannot
see - the node tree, the identities of the project and of its default fabric, and
the name - and the middle one only shows up as an assertion inside the first
pattern call. `projects.create()` does all of it, so this works from a blank file:

```python
import bpy, importlib                          # see "Loading it" above
qyapi = importlib.import_module(
    next(k for k in bpy.context.preferences.addons.keys() if k.split(".")[-1] == "Qianyi")
    + ".qyapi")

qyapi.projects.create("my project")               # identities, name and active index
pattern = qyapi.patterns.create([[0, 0], [100, 0], [100, 80], [0, 80]],
                              name="front", granularity_mm=10)
qyapi.projects.rename("my project", "skirt")
qyapi.projects.list()                             # [{name, datablock, active, patterns, ...}]
```

`datablock` is the node tree's own key, reported for a caller that has to find
the tree in `bpy.data`; it is not an address.

## patterns

pattern space is millimetres throughout - a vertex, an anchor, a handle.

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.patterns.list(project=None)` | - | every pattern: counts, fabric, mesh, validity, chain |
| `qyapi.patterns.get(name)` | pattern name | summary + edge table + the sewings on that pattern |
| `qyapi.patterns.points(name)` | pattern name | the outline vertices, in millimetres |
| `qyapi.patterns.create(points, name=None, granularity_mm=None, fabric=None, allow_crossing=False)` | `[[x, y], ...]` (mm) | the new pattern, with the name it got |
| `qyapi.patterns.set_point(name, index, xy, allow_crossing=False)` | vertex index, `[x, y]` | the edited pattern |
| `qyapi.patterns.add_point(name, edge, xy, allow_crossing=False)` | edge index or label, `[x, y]` | splits one straight edge |
| `qyapi.patterns.remove_point(name, index, allow_crossing=False)` | vertex index | merges the two edges that met there |
| `qyapi.patterns.set_handle(name, edge, which, xy=None, type=None, allow_crossing=False)` | 1 or 2, `[x, y]`, `VECTOR`/`FREE`/`ALIGNED` | the edited pattern |
| `qyapi.patterns.add_spline_point(name, edge, xy, allow_crossing=False)` | edge, `[x, y]` | makes the edge interpolate through it |
| `qyapi.patterns.remove_spline_point(name, edge, index, allow_crossing=False)` | edge, index | |
| `qyapi.patterns.add_internal_line(name, points, is_hole=False, closed=False)` | `[[x, y], ...]` (mm) | adds a cut |
| `qyapi.patterns.remove_internal_line(name, index)` | index | |
| `qyapi.patterns.transform(name, anchor=None, rotation=None, grain_dir=None, collision_layer=None, mirror=None)` | anchor in mm, angles in radians | places the pattern *in the pattern window*; the mesh does not follow (see Placement) |
| `qyapi.patterns.copy(name, mirror=False, anchor=None)` | anchor in mm | the copy, linked into the same instance chain |
| `qyapi.patterns.remove(names)` | one name or a list | what went, and the sewings dropped with it |
| `qyapi.patterns.validate(names=None)` | - | the patterns whose outline crosses itself |
| `qyapi.patterns.fabrics()` | - | the project's fabric names, the same list as `projects.fabrics()` |
| `qyapi.patterns.assign_fabric(name, fabric)` | fabric name | the pattern |

An outline is always a closed, counter-clockwise loop: `create` closes it, and
there is no open-pattern form. A name that is taken gets a suffix
(`collar` -> `collar.001`) and the answer reports both the requested and the
final name.

`patterns.get()` is the read an agent asks for most:

```python
{"name": "torso_front_half", "vertices": 4, "edges": 4, "generated": True,
 "chain": ["torso_front_half"],
 "edges": [{"index": 0, "label": "edge0", "kind": "straight",
            "v0": 0, "v1": 1, "p0": [0.0, 0.0], "p1": [-222.0, 0.0],
            "handle1": None, "handle2": None, "spline_points": 0,
            "length_mm": 574.3}],
 "sewings": [...]}
```

`kind` is `straight`, `bezier` or `spline`. `patterns.points()` carries the
coordinates, so a caller that only needs the topology does not pay for them.

### Symmetric editing

Choose the retained half in editor coordinates. X is horizontal (TOP or BOTTOM)
and Y is vertical (LEFT or RIGHT). Activation bakes the active rotation, then
uses the midpoint of the outer curve bounds. The offset reported by
`patterns.get()` is in Sketch millimetres. The axis follows later placement.

```python
qyapi.patterns.create([(40, -20), (240, -20), (240, 100), (40, 100)], name="front")
change = qyapi.patterns.symmetry("front", "Y", "RIGHT")
qyapi.patterns.set_point("front", 1, [250, -20])  # opposite x becomes 30
qyapi.patterns.add_internal_line("front", [(175, 30), (210, 30)])
qyapi.patterns.symmetry("front", "OFF")  # keep both halves and both lines
```

All readers of a Sketch share this edit. Detach for independent editing.
Each addressed point or edge drives its own side. A centered point slides
along the axis. A crossing line with no unambiguous driving half is refused.
Re-read indices after topology edits. Activating symmetry requires exactly
two distinct junctions. Disable it before separating the piece with a cut.

`lost_spans` lists zero-based triples (sewing, side, span) from before the
edit. Repair an empty sewing side before simulation. To copy a seam explicitly,
call `qyapi.sewings.mirror(0)` for sewing 0 after enabling symmetry on both
patterns. Both paths need distinct reflected edges. Duplicate seams are refused.

### Crossing outlines while building

Every geometry write takes `allow_crossing=False`:

```python
qyapi.patterns.set_point("front", 2, [-20, 40])                        # refused: the outline would cross
qyapi.patterns.set_point("front", 2, [-20, 40], allow_crossing=True)   # applied for this call
```

With the flag on, that one call may leave an outline that crosses itself. The
answer says what happened: `outline_validity: "invalid"`, the `crossing` point,
and `mesh_stale: true` - because the mesh stage never samples a crossing outline,
so the pattern keeps the mesh it had (a pattern created crossing has none at all).
A simulation will not start while a participating pattern crosses. There is no
setting behind the flag: the next call refuses again, and the scene's own Check
Self-Intersection switch is not read or written by the surface.

A generator rebuild is not gated by the flag at all. A parameter change already
writes what the parameters describe, lets the mesh stage keep the previous mesh
where the outline crosses or is degenerate, and names what it left unusable:

```python
qyapi.generators.set_params("skirt", {"flare": 2.4})
# report: {..., "invalid_patterns": 1, "invalid_pattern_names": ["skirt_panel"],
#          "stale_meshes": ["skirt_panel"]}
```

## Placement

`qyapi.help("placement")` is this section.

The pattern window is a view onto the pattern's own 2D space, placed there by the
pattern's own transform: `pattern.anchor` (millimetres) and `pattern.rotation`.
That transform moves what the window draws - the outline, the points, the seam
preview - and nothing else.

The mesh is built from the pattern's own coordinates (its Sketch), so the mesh a
pattern gets when it is first generated sits where the pattern's own 2D position
puts it, with no view offset: at that moment the window and the scene agree. From
then on they are independent - `patterns.transform()` moves the window, and only
the mesh object's own transform moves the mesh.

The simulation runs a pattern's mesh object, so arranging a garment is arranging
those objects:

- the object's own transform is the placement - location, `rotation_euler` and
  `scale`. A mirror copy carries `scale.x = -1`. `object.matrix_world` is what
  the engine is handed, and what a viewer has to read to know where a panel is;
- the shape keys `QYBasis` (the rest pose) and `QYSim` (the simulated positions)
  are in that object's local space, and `sim.prepare()` hands the engine
  `QYSim`. Writing `QYSim` is therefore how a caller starts a run from a form the
  physics did not produce: put the panels where they belong, then let the solver
  begin there;
- give the seams room. The two panels a seam joins should start near each other
  but not on top of each other: the sewing pulls its sides together, and a
  garment that starts folded through itself stays folded;
- cloth that has to end up *on* a body has to start on it. The engine looks for
  contacts within a few millimetres, so a panel left in its own plane falls
  through the avatar instead of draping over it.

There is no measurement source and no automatic placement: a caller places the
panels from the pattern's own coordinates (the edges report their endpoints) or
from what the scene shows, and the judgement calls - which panel is the front,
which way a sleeve faces - are made by looking, or by asking the user.

What has to end up inside something has to start inside it. A sleeve's two
halves belong on tangent planes of the arm - one in front of it, one behind,
each clear of its surface by a fraction of the cloth's own thickness - so that
closing the sleeve's own two long seams wraps the tube around the arm. Laid in
the torso's own front and back planes instead, the tube closes beside the arm
and the sleeve is left hanging off the armhole.

A flat panel cannot be both "next to the other panel's edge" and "lying on the
body", and a sleeve is where the two pull apart: placed tangent to the arm, its
armhole edge starts several centimetres from the bodice's armhole edge, and
closing that seam moves the sleeve; placed beside that edge, the sleeve never
contains the arm. Decide which fit is being judged, place for it, and check by
looking before the seams are made.

Two of the arrangement's own traps:

- a half placed with a 180 degree turn about the vertical lands on the other
  side of the centre line, so the panel that sits on the left is that half's
  *mirror* copy. What each name is on is read from the pattern names, not from
  the side it appears on, and the seams have to be made on those same members;
- a seam is made once. Sewing the same pair of edges a second time is refused
  ("that seam was refused: Sewing overlap!!!"), so a script that re-runs a build
  reads the seams it already has instead of making them again.

Fabric thickness is the shell the cloth is given, and the shipped 0.1 mm leaves
contact no room: a sleeve or a bodice then reads as the body poking through it.
1 mm to 2 mm is what keeps a garment out of the body, and raising a contact
stiffness on its own does not replace it.

Two switches are worth the time before a seam is trusted:

- the 3D viewport panel's "Seams" switch (`scene.qmyi.view3d_seams`) draws a line
  between every paired stitch vertex of every seam, in the seam's own colour,
  from the evaluated pattern meshes - a mispaired side shows as a long line. It
  is rebuilt when the meshes or the objects move, so it follows a rebuild;
- Blender's own Face Orientation overlay tints back faces red, which says whether
  a panel ended up inside out. It is `space.overlay.show_face_orientation` on the
  viewport, and it is the one overlay worth turning *on* while a panel is judged
  - a screenshot carries it, so the picture itself can be the evidence;
- a screenshot taken through the viewport carries Blender's own overlays - the
  wireframe and the face-orientation colours - and not the add-on's, so the seam
  preview cannot be read off one. Turn the wireframe overlay off to judge the
  cloth's shape, and judge a seam in the window itself, where it is drawn.

## Sewings

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.sewings.list()` | - | every seam, both sides, colour, stitch count |
| `qyapi.sewings.of(pattern)` | pattern name | the seams that touch that pattern |
| `qyapi.sewings.sew(edge_a, edge_b, flip=False, color=None)` | each edge as `(pattern, index)` or `(pattern, label)` | the new seam |
| `qyapi.sewings.sew_at(pattern_a, edge_a, position_a, pattern_b, edge_b, position_b, color=None)` | a position 0..1 on each edge | the new seam |
| `qyapi.sewings.set_color(index, color)` | index, `[r, g, b]` | the seam |
| `qyapi.sewings.remove(index)` | index | what was removed |
| `qyapi.sewings.add_span(index, side, pattern, edge, end_edge=None, pos1=0.0, pos2=1.0, reverse=False)` | seam index, side 1 or 2, the pattern, both ends as an index or a label | the new mapping report |
| `qyapi.sewings.remove_span(index, side, span)` | seam index, side, run index | the new mapping report |
| `qyapi.sewings.move_span(index, side, span, offset)` | seam index, side, run index, how far to move it | the new mapping report |

Every seam read reports each side as its list of drawn runs, and carries
`stitch_count` and `stitch_error`. The two sides of a seam are not compared in
length: a seam whose sides differ still stitches, by progress along each side,
because that difference is the material the longer side gathers - a puff sleeve
into its armhole, a band onto an edge with ease. `stitch_error` is set only when
the two sides cannot be paired at all.

Both create calls go through the add-on's own click-based sewing: `sew` hands
over each edge's first point, or the second edge's second point when the flag is
on, and `sew_at` hands over the positions given. The direction is whatever that
sewing decides, so a seam here is the seam the editor makes for the same points.
A colour is used as given, otherwise a random saturated one.

## Folds and shortening

In **Pattern → Entities**, select individual edges or seam halves. The fold
belongs to the complete seam. Shortening applies to the selected side or
sides. Internal segments also offer a whole-line edit. The dialog displays
degrees and percentages. A positive angle folds toward the material front,
zero means flat, positive shortening gathers and a negative value lengthens.
Only interior hinges support a segment fold. For an outline, use a seam fold.
An edit stops the current run and requires preparation again. It leaves the
paper pattern, grid resolution and stitch count unchanged.

### Folded dart guide and gathered seam

The following design example assumes a registered add-on and a fresh scene.
The internal path marks a dart fold. The two parallel panel edges are sewn
with independent shortening on the first side. Position the panels before
stepping a real garment.

```python
from math import radians

qyapi.projects.create("Pleat")
for name in ("Front", "Facing"):
    qyapi.patterns.create([[0, 0], [120, 0], [120, 160], [0, 160]],
                          name=name, granularity_mm=8)
qyapi.patterns.add_internal_line("Front", [[60, 0], [60, 40], [60, 80]])
qyapi.sewings.sew(("Front", 1), ("Facing", 3), flip=True)
qyapi.data.mesh.rebuild()
dart = qyapi.refs.describe("Front")["paths"][1]["edges"][0]
qyapi.patterns.set_edge_rest("Front", dart, fold_angle_rad=radians(35),
                             whole_line=True)
seam = qyapi.sewings.list()["sewings"][0]["ref"]
qyapi.sewings.set_rest(seam, fold_angle_rad=radians(-15),
                       shortening_a=0.10, shortening_b=0.0)
data = qyapi.data.mesh.read("Front", fields=["edges", "angles", "compress"])
```

- `patterns.set_edge_rest(name, edge, *, path=0, fold_angle_rad=None,
  shortening=None, whole_line=False, project=None)` accepts an index, label or
  scoped edge reference. Path 0 is the outline. Internal paths start at 1.
  A reference supplies its path. Edits affect all readers of the sketch
  and the reflected edges of an enabled symmetric design. Detach first
  for an independent copy. Generated sketches require detaching the generator.
- `sewings.set_rest(index, *, fold_angle_rad=None, shortening_a=None,
  shortening_b=None, project=None)` accepts a current index or seam reference.
  Reversing a side changes the traversal while preserving its setting.
- Angles use radians in the range ±π and shortening is a fraction below 1.
  Omitted values stay unchanged. Zero clears the specified field. Synchronize
  or discard deferred simulation positions before editing. Use
  `data.geometry.read` and `data.sewing.read` to inspect the material records.
- Request `angles` and `compress` explicitly for signed float32 solver arrays.
  Each value addresses the corresponding local mesh edge. The angle sign
  accounts for the incident face and the reflection. Compression is the
  negative of shortening. The seam hinge reads side A. A fold that would
  also affect an unrelated internal hinge is refused. Use an outline for A
  when sewing an outline to an internal path. Conflicting edge assignments
  are diagnosed on resolution before engine binding.
- Authored fold angles and shortening use shared QYDP geometry inputs.
  For folds choose discrete-shell GN or AOGS. IBM quadratic accepts shortening
  alone and cannot use nonzero fold angles. XPBD uses a dihedral constraint
  for either discrete-shell selection. Solver dynamics and stability differ.
  Prefer PDNewton for clothing. XPBD and Explicit are experimental.
- The spring model
  changes an edge's rest length directly. FEM_BW scales the whole rest
  triangle by the mean of its three edge factors. A 10% request on one edge
  scales an isolated triangle uniformly by about 0.9667. Physical edge length
  depends on neighboring fabric and constraints. See the
  [verification notes](../openspec/changes/edge-seam-rest-shape/verification.md).

## Physical fabrics

Inspect `qyapi.projects.fabric(name)` before editing. The active model is selected by
`physical`. Old files and the project seed fabric retain their multiplier inputs.
The Fabric panel's Add button creates a physical fabric on a compatible backend
with FEM_BW and GN or AOGS. Use Match current stiffness on an old fabric to
translate its current response coefficients, or enable Physical fabric to use
the separately stored physical values.

```python
f = qyapi.projects.set_fabric("Default Fabric", weight=100.,
                              membrane_n_m=[1000., 500., 100.],
                              flexural_unm=[50., 25.])
print(f["extension_pct"], f["bending_length_mm"])
```

- API order is warp, weft, then shear for the membrane. Bending takes warp and
  weft in micro-newton metres. Warp follows the drawn grain arrow, initially
  vertical. The solver receives the arrow angle in radians and bending in N m.
- Design exposes five relative resistance sliders. Larger values resist deformation.
  Each is logarithmic. The 0 to 100 spans are 10 to 100000 N/m for stretch, 1 to
  10000 N/m for shear and 0.03 to 30000 µN m for bending. Values outside this
  range remain intact until a slider edit. These scales are specific to Qianyi.
- Swatch shows nominal small-strain extension at 10 N/m (percent = 1000 / modulus)
  and bending length in mm (100 times the cube root of rigidity in µN m divided
  by the product of 9.80665 and mass in g/m²). Units edits the coefficients directly.
  Bending length is a derived characteristic length, not tip displacement.
- Any physical coefficient switches the API to physical mode. Legacy stretch or
  bending selects multiplier mode. Pass just one family in a call. A switch alone
  recovers the values stored for that mode. Out-of-range inputs are rejected.
  Conversion uses the current scene scale and cannot match a disabled or zero
  coefficient. Global legacy stiffness values do not scale physical materials.
  Stiffened panels still scale both families. Prepare again after changes.
- With permission to simulate, use `qyapi.sim.prepare(preset="fabric_swatch")`
  on a separate swatch to check material behavior. This uses a 1 ms PDNewton
  step and a higher PCG budget without saving the preset to the scene. Load,
  constraints, time step, iteration budget and triangulation affect results.
  See the [cantilever test overview](https://store.astm.org/standards/d1388)
  for the distinction between bending length and flexural rigidity.

## Generators

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.generators.list(project=None)` | - | every generator with parameters and patterns |
| `qyapi.generators.get(name)` | generator name | the parameter table, the slots and the patterns |
| `qyapi.generators.create(component_id, params=None, name=None)` | parameter map | the generator and the patterns it built |
| `qyapi.generators.set_params(name, params)` | parameter map | the rebuild report |
| `qyapi.generators.rebuild(name)` | - | the rebuild report |
| `qyapi.generators.detach(name)` | - | the patterns, now ordinary |
| `qyapi.generators.remove(name)` | - | the generator and its patterns |

`set_params` writes every parameter and rebuilds **once**, then reports what the
rebuild did: `in_place`, `rebuilt`, `created`, `removed`, `remapped`,
`dropped_spans`, `dropped_sewings`, `invalid_patterns`. `dropped_spans` counts
the drawn runs of a seam whose edge the rebuild could not match (the run goes,
the seam keeps the rest), and `dropped_sewings` counts the seams left with a side
holding no run, which the guard reports as incomplete. A parameter the component
does not declare is refused; a value outside its range is pulled back to the
nearest bound.

The report also carries `simulation_before` and `simulation_carried`: the mesh
stage interpolates a pattern's previous simulated positions onto the new mesh, so
after a parameter change the result may be off its rest pose. Ask before
settling it with simulation (`qyapi.sim.prepare()` then `qyapi.sim.step(n)`).

## Components

See [GC Library](project-library.md) for multi-library binding, scaffolding, source review,
batch reload and optional 3D placement. Announce a new library path and purpose before
creation. Ask when the destination is ambiguous. Ask before simulation.

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.components.list(project=None)` | optional project | installed components and the named project catalog |
| `qyapi.components.info(component_id)` | id | one component's entry |
| `qyapi.components.build(component_id, params=None)` | parameter map | the outlines, the edge labels and the outline check |
| `qyapi.components.reload()` | - | re-reads the user component folders |

`components.build()` changes nothing in the scene: it is the loop to use while
writing a component - build it, look at the outlines and the check, then put a
generator into the project with `generators.create()`.

## Simulation

For recorded animation, see [record, scrub and resume](animation-cache.md).
Live stepping, playing a stored pose and restoring solver history serve
different purposes. Resume requires compatible PDNewton checkpoints and
Apply on Start. Stop the run before changing topology. Cache overwrites and
clears are outside Blender undo. For an editable example, the Alpha 3
package contains the driven canopy in `04_Rainbell_Motion.blend`.

| Call | Arguments | Returns |
| --- | --- | --- |
| `qyapi.sim.status()` | - | mode, prepared flag, engine binding, substeps, solver and last error |
| `qyapi.sim.parameter_schema()` | none | managed field descriptors keyed by name |
| `qyapi.sim.presets()` | none | versioned solver presets with expanded parameters |
| `qyapi.sim.parameters(source="scene")` | `scene` or `run` | resolved settings, origins and configuration identifier |
| `qyapi.sim.prepare(solver=None, parameters=None, step_h=None, *, preset=None, wind=None)` | solver, managed overrides, seconds, optional preset and wind | managed settings, run ID, participants, geometry counts and scene differences |
| `qyapi.sim.configure(*, solver=None, parameters=None, step_h=None, preset=None, run_id=None, wind=None)` | edit fields or supply the current run ID alone | stored settings, changes and undo status |
| `qyapi.sim.step(frames=1, dt=None)` | engine substeps (int >= 1), seconds per substep | metrics for the call |
| `qyapi.sim.start()` | - | status after the timer-driven run starts |
| `qyapi.sim.stop()` | - | status after it stops |
| `qyapi.sim.read(patterns=None)` | one pattern name or a list | `{"objects": [{name, object, vertex_count, local, world, non_finite}]}` |
| `qyapi.sim.reset()` | - | how many objects went back to the rest pose |
| `qyapi.sim.check_intersections(*, scene=False)` | optional scene snapshot | source, clear flag, edge–face hits, degenerate count and first conflicting objects |
| `qyapi.sim.contact_status()` | loaded simulation | clipping counters, minimum travel fraction, blocked state and an optional obstruction |
| `qyapi.sim.memory_usage()` | loaded simulation | tracked device buffer capacities and shares by subsystem |

The intended sequence is `prepare()` once, then `step()` as often as needed,
then `read()`. `prepare()` owns the order the engine needs: refresh identities,
test every outline, apply the solver parameters, build the payload (regenerating
a mesh whose granularity changed) and hand it to the engine. It is repeatable.

### Contact protection and grabbing

Use **Check Mesh Intersections** in the 3D Simulation panel to inspect the
simulation meshes without advancing time. Rebuild stale meshes first.
**Free** and **Strict** set editable PDNewton values for the next run.
Fine-tune them under **Solver → Protection**. The matching Qianyi_DP
extension is required for diagnostics, protected stepping and spring picks.

~~~python
sim = qyapi.sim
check = sim.check_intersections()
if check["clear"]:
    run = sim.prepare(preset="strict", parameters={"pick_omega": 85.0})
    sim.step(10)
    print(sim.contact_status())
    print(sim.memory_usage()["fractions"])
else:
    print(check["crossings"], check["degenerate"], check["objects"])
~~~

- Free retains direct grabbing and allows recovery from crossings. Strict
  enables experimental Planar-DAT, three sliding passes and spring grabbing,
  and turns off edge–face recovery. Combine either preset with overrides,
  e.g. `sim.configure(preset="free", parameters={"pick_spring": True})`.
  Use `sim.presets()` for all values. Configure changes the scene while
  prepare applies temporary settings. Captures record the resolved parameters.
- Increase `pick_omega` (rad/s) for a firmer response. `pick_damping` is the
  damping ratio and `pick_max_dv` limits speed change per spring per step
  (m/s). Lower `dat_relaxation` for more conservative travel. More
  `dat_slide_passes` (0–4) may reduce sticking at an additional GPU cost.
- The check reads the active run or an idle scene. Use `scene=True` for a
  synchronized scene snapshot while live playback is stopped. A hit counts
  an edge against a face. Legal seam coincidences are allowed. The check
  covers simulation surfaces, excluding collisions between two obstacles.
  It does not validate thickness or the final rendered surface.
- Strict requires a separated start. If an update is blocked, stop playback,
  inspect the meshes and collider motion, fix the conflict and prepare
  again. For existing crossings, try Free or reposition the panels first.
  A clipped step can still advance. Check `limited_steps` and the latest
  `min_fraction` when diagnosing slow movement.
- On a blocked scripted update, newer engines also provide one example under
  `sim.contact_status()["obstruction"]`. The same dictionary is available
  as `QyapiError.entity` on `sim.step` or `data.simulation.advance`.
  Check for its presence when supporting older extensions. `run_id` identifies
  the failed run. `update` counts attempted engine updates from one in this
  run, and `substep` counts from zero within the failing update. These
  counters are independent of Blender's animation frames.
- The obstruction's `features` map the native global indices to objects and
  local indices from the original participant table. Each entry includes
  `object`, `index`, `role`, `owner` and `mesh_signature`. Use `vertices` for
  a point–face or edge–edge pair, or `edge` and `face` for a static hit.
  A driven vertex is marked with `driver` in the corresponding feature.
  Check the signature before using these indices on a new mesh.
- A `collider_limit` includes the attempted closing component in metres
  (`projected_travel_m`) and the permitted `fraction` for that constraint.
  A `no_separator` or `seam_sweep` means motion could not be certified.
  A blocked step can have a clear rollback pose. The example can vary
  between runs when multiple constraints fail. A new prepare clears it.
- **Refresh GPU Memory** reports tracked buffer capacities in MiB. Each
  fraction uses `total_bytes` from the same sample, excluding driver overhead
  and unrelated Blender allocations.

### Wind

Open **3D View → Qianyi → Solver → Wind**. Use PDNewton. Off submits zero
world velocity and zero turbulence while keeping the authored values for
later. Pressure is independent. A file without an explicit wind mode can
inherit nonzero legacy velocity or turbulence as Manual. Use **Disable saved
wind** to turn this off explicitly. With automatic application disabled,
standalone UI runs remain under external control.

Manual uses a world XYZ vector in m/s. This example starts an experiment
on an existing garment, changes direction without losing the binding and
disables wind before the next update.

```python
run = qyapi.sim.prepare(wind={"mode": "MANUAL", "velocity": [1.1, .15, .09],
                             "wind_gust": .37, "wind_gust_frequency": .77,
                             "wind_turbulence": .35, "wind_turbulence_scale": 4})
token = run["run_id"]
qyapi.sim.step(14)
qyapi.data.simulation.set_wind(token, velocity=[-2.5, .61, .09])
qyapi.sim.step(14)
print(qyapi.sim.wind("run")["last_submitted"])
qyapi.data.simulation.set_wind(token, mode="OFF")
qyapi.sim.step()
```

Blender Wind takes one explicitly chosen Wind object. Its evaluated local +Z
axis is normalized in world space and multiplied by signed strength and
`scale` (m/s per strength unit, default 1). This is a user-defined mapping.
The vector applies globally. Translation, spatial falloff, shielding and
native field noise are ignored. Use the solver's gust and turbulence instead.
A missing controller or singular direction stops the affected run.

```python
import bpy
from math import radians

bpy.ops.object.effector_add(type="WIND")
fan = bpy.context.object
fan.field.strength = 3
fan.rotation_euler[1] = 0
fan.keyframe_insert(data_path="rotation_euler", frame=1)
fan.rotation_euler[1] = radians(90)
fan.keyframe_insert(data_path="rotation_euler", frame=25)
bpy.context.scene.frame_set(1)
qyapi.sim.configure(wind={"object": fan.name, "scale": 2})
print(qyapi.sim.wind()["resolved"]["velocity"])  # [0, 0, 6] m/s
```

Start animation simulation from frame 1 and play sequentially. The controller
turns toward world +X. Animation holds one sample for each timeline frame.
Free simulation reads the source on the main thread and consumes the latest
numeric update at a solver boundary. Scripted stepping samples once per
`step` or `advance` call. Set the desired timeline frame before calling it.
An unchanged numeric field reuses its prior submission and timestamp.

- `sim.wind(source="scene")` reports authored source values, the currently
  resolved vector and the last submission for the active binding if available.
  Use `source="run"` for a temporary run. These are frontend observations.
- `sim.configure(wind=...)` edits the scene. `sim.prepare(wind=...)` creates
  a temporary trial. To keep a synchronized trial use
  `sim.configure(run_id=token)` and save the Blender file separately.
  The object link survives renames. A scene capture records one resolved
  sample, independent of subsequent animation.
- `data.simulation.set_wind(run_id, wind=None, **fields)` takes a dictionary
  or keyword fields. Omitted channels retain their values. A vector selects
  Manual. An object name selects Blender Wind. Do not combine the two.
  A wind-only update keeps the binding and the current cloth pose.
- Inspect `sim.parameter_schema()` for the eleven Wind scalars, their
  units and limits. Use the managed fields rather than copying a panel's
  internal dictionary, which can contain developer-only keys.
- Requires a two-sided wind build for correct negative normal flow. Older
  engines can push back-facing cloth in the wrong direction. Run
  `tools/probe_wind.py` in a fresh background Blender process to check it.

### Choosing and saving solver settings

`sim.parameter_schema()` describes the fields managed by Qianyi. Each entry
includes the type, unit where applicable, bounds or choices, default, group
and applicable solvers. Prepare again to use changed settings. Use
`sim.presets()["fitting_v1"]["parameters"]` to inspect the fitting overlay.
Fresh scenes use a 0.0045 second PDNewton step and five outer iterations.
The first PCG solve gets 20 iterations and the next four get 5 each.
The tangent is assembled every other iteration. Drag follow defaults to 0.1
and the velocity limit is 1 m/s. The explicit `fitting_v1` overlay retains
two outer iterations with PCG budgets of 20 and 6. A first budget of zero
uses the regular linear budget on every iteration.

Unset scene fields inherit the current defaults individually. An old file
that explicitly stored 7 outer iterations and 13 linear iterations now uses
20 on the first round and 13 on each of the next six unless a first budget
was saved. A custom entry for a newly managed key supplies its value when
the typed property is unset. Conflicting definitions produce an error.
Use `configure(parameters={...})` to explicitly settle a conflict.

`prepare` starts with the scene values for the selected solver. A preset
overlays only its listed fields, preserving independent scene choices such
as gravity and sewing stiffness. Caller values take precedence. Passing
`parameters={}` has the same meaning as omitting it. Two explicit step
limits must agree at engine precision. Pass the solver name as `solver=`.
Unknown public fields, invalid types, non-finite values and out-of-range
values raise `QyapiError` before a new submission.

```python
sim = qyapi.sim
print(sim.parameter_schema()["pd_first_linear_iters"])
print(sim.presets()["fitting_v1"])
run = sim.prepare(preset="fitting_v1", parameters={"linear_iters": 9})
sim.step(10)
print(sim.parameters(source="run")["scene_differences"])
saved = sim.configure(run_id=run["run_id"])
assert saved["configuration_id"] == run["configuration_id"]
```

`configure` changes the current Blender scene, shared by its projects.
A partial edit writes only selected fields. A current synchronized stepped
run ID persists the whole managed solver block, even values equal to today's
defaults. Pass that ID alone. Stop live runs before editing and sync deferred
work first. An incompatible edit retires the old binding. Save the Blender
file separately. After reopening, compare the new configuration identifier
with the saved one. Pose and garment JSON exports do not store solver history.

The run query identifies what the frontend submitted. It includes the
solver, managed `parameters`, per-key `sources`, a configuration identifier,
`run_id` and current differences from the scene. Scene queries include
`stored` keys. A configuration identifier covers the solver, normalized managed values and authored wind source.
It does not identify an animated field sample. It excludes the engine build, unverified developer
keys and geometry. Verify the loaded engine independently. Older builds
can silently ignore keys. `unverified_keys` includes custom names observed
in this process. External engine writes are invisible. Restart Blender to
clear unknown experimental state when comparing runs.

Calling `sim.start()` after preparation carries the prepared settings into
a fresh live binding. Standalone UI starts use the scene. With automatic
application off, standalone starts leave the engine under external control
and the run query raises `EXTERNAL_SETTINGS`. The toggle stays unchanged
when editing settings. Animation keeps its own frame subdivision policy.

For comparison with the former default budget, use the following temporary
overrides on the same scene. Set `pd_first_linear_iters` to zero even when
restoring an explicitly stored outer and linear budget.

```python
old = dict(pd_iters=5, linear_iters=2, pd_first_linear_iters=0,
           pcg_levels=0, pcg_min_iters=10, pd_step_regularization=0,
           friction_radial_blend=0, pd_regularization_speed=0)
run = qyapi.sim.prepare(parameters=old)
```

### Stepping and live simulation

`step()` advances the engine on the calling thread and applies the result to the
pattern meshes before returning, so the number of engine substeps depends on the
argument and not on machine load. A live run and stepping exclude each other,
and whichever one is refused says which mode is active.

Metrics for a step call:

```python
{"substeps": 10, "frames": 20, "wall_time_s": 0.25,
 "total_wall_time_s": 0.46, "substeps_per_second": 40.6,
 "step_h_s": 0.0045, "mode": "prepared",
 "engine_statistics": {"residuals": {...}}}
```

`substeps` is what this call advanced, `frames` is the total since the session
was prepared (one engine update is one simulated frame of `step_h` seconds, the
number the patterns call a frame). `engine_statistics` carries what the engine
reports, unchanged; a statistic the engine does not offer is absent rather than
reported as zero.

Modes: `idle`, `prepared`, `stepping`, `live`, `failed`. A step that fails
leaves the session `failed` and needs a new `prepare()`: after an engine
exception its own state is not knowable from outside. `engine_bound` reports
that the manager holds an engine object, not that a run is ready - readiness is
`prepared`.

## The data model

`qyapi.help("objects")` prints this; the surface is smaller than the add-on, so
this is the part that covers what the calls do not.

```
PROJECT   one Blender node tree of type QianyiNodeTree (bpy.data.node_groups)
          .name, .patterns, .sewings, .fabrics, .generators

SKETCH    the drawn geometry of one instance chain, in the pattern's own space
          .vertices, .edges, .internal_lines
          One Sketch serves every member of a chain; patterns.detach() gives one
          pattern a Sketch of its own.

PATTERN   one pattern: its own identity and settings, and the derived data taken
          from the Sketch it reads
          .name, .sketch, .fabric, .granularity (mm), .collision_layer,
          .mesh_object, .anchor, .rotation, .grain_dir,
          .validity_state (unknown | valid | invalid)
          .anchor and .rotation place the pattern *in the pattern window*; the
          mesh does not follow them (see Placement)
    VERTEX         .co  (x, y)
    EDGE           .vertex_index (two indices), .handle1, .handle2,
                   .handle1_type, .handle2_type (VECTOR is a straight edge)
    INTERNAL LINE  .edges, .sketch, .is_hole (a cut inside the outline)

SEWING    one seam between two patterns
          .side1 and .side2, each a list of drawn runs on one pattern, in the
          order they were drawn: a run is a start edge and position, an end edge
          and position, and a reverse flag. The side's own record names the
          pattern it was made on: an edge serves its whole instance chain, so
          the record is what says which member a seam joins. Plus .color.

FABRIC    .weight (g/m^2), .thickness (mm), .friction, .stretch, .bending

OBJECT    one Blender mesh object; a pattern's mesh lives here
          .qmyi_simulation_props: participate_in_simulation, collision_layer,
          is_pattern_mesh, pattern, get_simulation_vertices()
          shape keys: QYBasis (rest pose), QYSim (simulated positions, local space)
          .matrix_world is where the simulation runs it, so a pattern's mesh
          object is the pattern's placement in the scene (see Placement)
```

### Reaching into Blender data directly

Permitted, but discouraged. It is the answer when a call is missing, and the
add-on cannot stop a script from doing it - but it bypasses two things:

* **The identity map.** `global_data.uuid2obj` is in memory only. Undo, redo and
  loading a file clear it, and it is what resolves a mesh back to its pattern
  and a sewing back to its edges. After a direct write - or after any undo -
  call a surface entry point (they all refresh it first) or
  `Qianyi.model.model_data.refresh_all_uuids()`. Skipping it gives
  `obj.global_uuid != uuid, -1062000418 != -945774949` and similar, and in this
  add-on that path ends in a crash rather than an exception.
  An identity that names nothing is reported, loudly, with the call stack that
  asked for it (`can not find uuid ...!`) - and the fix is always that whatever
  removed the element dropped it from the selection that named it
  (`QianyiProject.forget_selected`), never to silence the lookup.
* **Derived data.** A pattern's sections, mesh and sewing stitches are derived;
  editing vertices, edges or handles directly leaves them stale until the next
  `mark_geometry_changed()` / `generate_mesh()`, which `prepare()` runs for you.

### The two layers of a pattern's data

A pattern's data is in two layers, and a script that reads or writes geometry
should know which one it is touching:

* the **Sketch** holds what a pattern maker drew - vertices, edges with their
  handles and spline points, internal lines - and the first section stage built
  from them: one section per edge, cut where the curves cross. An instance chain
  shares **one** Sketch, so a copy and its source read the same geometry and
  cannot drift apart. `patterns.list()` / `patterns.get()` report the Sketch a
  pattern reads, and `patterns.detach(name)` gives one pattern a Sketch of its own;
* the **Pattern** holds the pattern's own identity and settings - name, placement,
  granularity, fabric, collision layer, simulation state, its mesh - and the
  derived data taken from the Sketch for *that* pattern: its own copy of the
  section stage, its samples, its mesh, and the walk its seams make.

A chain is what shares a Sketch, and nothing else: there is no list of members
to keep in step, `patterns.copy()` joins a chain by pointing the copy at the
source's Sketch, and `patterns.detach()` leaves it by giving that pattern a Sketch
of its own. A geometry edit therefore reaches the whole chain by itself.

Three rules follow from that:

* a write goes through the Sketch, and the **Sketch marks the patterns that read
  it**: one write reaches every member of the chain, and each member's outline
  state, its copy of the stage, its samples and its render line are marked with
  it (`Pattern.mark_geometry_changed`). Placement, granularity, fabric and
  collision layer are a pattern's own fields and mark nothing;
* a marked pattern rebuilds when the next reader needs it - the mesh path, the
  simulation prepare - and a topology edit meshes before it returns, for every
  pattern that reads the Sketch it wrote (`Sketch.rebuild_meshes`): the meshes
  are not shared, so a member left marked would draw the shape that used to be
  there. A seam edit only marks: the patterns it reaches resample and remesh when
  they are next needed. An outline that crosses itself is refused instead: the
  pattern keeps the mesh it had and records why in `mesh_error`;
* a reload or an undo leaves no session data behind, so the first reader of a
  reopened pattern builds its copy of the stage and its samples again. Nothing
  has to be trusted across a file.

An older file is **not converted** when it is opened: a pattern that names no
Sketch reports no geometry, a seam side that names no pattern has no side, and the
file has to be converted by hand.

What the editor draws follows the model: a topology edit marks the patterns that
read the Sketch, and the next draw rebuilds their lines, points and control
points. A tool that writes into a Sketch's collections itself sends the same
write signal, so a script that goes through the surface never has to ask for a
redraw of its own.

Deleting an element makes the wrappers of the following elements shift, so a
uuid read before a delete cannot be used after it - resolve again.

## Units

* A pattern's own 2D space is **millimetres**: a vertex coordinate, the
  granularity, and the tolerance the mesh stage uses are all in millimetres.
* Mesh objects, object space and world space are **metres**: the pattern's mesh
  is built with its points divided by 1000, so 1000 pattern units are 1 m. A
  550 mm pattern becomes a 0.55 m mesh.
* `pattern.granularity` is a ceiling on vertex spacing, not the resulting edge
  length: 5 mm gives a mesh of roughly 3.6 mm edges.
* Fabric thickness is millimetres; fabric weight is g/m².
* `pattern.rotation` and `pattern.grain_dir` are radians.
* `prepare(step_h=...)` and `step(dt=...)` are seconds per engine substep.

## Undo granularity

One write call leaves one undo step, labelled `Qianyi: <message>`. A read call
never touches the undo stack.

```python
with qyapi.transaction("build the front pattern"):
    ...                      # every write inside is one undo step
```

Nesting collapses; only the outermost block pushes, under its own message.
`push=False` leaves the undo stack alone entirely.

Inside a transaction, do not call an operator that carries the `UNDO` option -
every editing operator in this add-on does - because it pushes its own step and
splits the batch. That is why the surface calls the model layer, not operators.

A session with no window cannot undo at all: a write still applies and a
transaction is not an error there; `prepare()` simply reports `undo_step:
False`. Simulated positions are not an edit: `step()` and `reset()` push no
step.

## Deliberately not offered

* No entry point opens a menu, a popup or a file browser.
* Each side belongs to one pattern. Use `sewings.add_span`, `sewings.move_span`
    and `sewings.remove_span` for ordered runs on that pattern.
* No measurement source: every parameter is a number the caller supplies.
* No automatic avatar fitting. Some components provide an optional initial guide
  through `generators.arrange()`. See Placement for the
  two things that make it work (the mesh object's transform, and the shape key
  the run starts from) and for the switches that show whether it went wrong.
* No gesture tool: the pattern pen, the internal-line pen, the sewing tool, box
  select and the 3D pick are drawn interactions rather than calls with
  parameters, so nothing here opens one. That is also why the editor documents
  them as the exception to Blender's adjust-last-operation panel - a gesture has
  no number to adjust, while a geometry command (a division, a corner, a fan)
  shows its numbers there and can be re-run from them.
* No MCP protocol layer: this surface is plain Python for a client that already
  knows how to run a statement inside Blender.

## Worked example

A collar on a generated torso, starting from an empty file and settled after the
parameters change:

```python
import bpy, importlib                          # see "Loading it" above
qyapi = importlib.import_module(
    next(k for k in bpy.context.preferences.addons.keys() if k.split(".")[-1] == "Qianyi")
    + ".qyapi")

qyapi.projects.create("collar demo")                  # a blank file is enough

torso = qyapi.generators.create("gc_tee_torso", {"bust": 92.0, "shirt_length": 1.3})
front = torso["slots"][0]["pattern"]

collar = qyapi.patterns.create([[0, 0], [250, 0], [260, 45], [-50, 45]],
                               name="collar", granularity_mm=10)

# Building a shape may pass through an outline that crosses; say so per call,
# then fix it before anything is meshed or simulated.
qyapi.patterns.set_point("collar", 0, [-10, -10], allow_crossing=True)
qyapi.patterns.set_point("collar", 0, [0, 0])
qyapi.patterns.validate()                             # nothing crossing before a run

qyapi.sewings.sew(("collar", 2), (front, 0))          # and flip=True for the other pairing
qyapi.sewings.of("collar")                            # what is on it now

qyapi.sewings.add_span(0, 2, "collar", "hem")          # one edge to two short ones
qyapi.sewings.add_span(0, 2, "collar", "hem2")         #   -> one seam, two runs
qyapi.sewings.move_span(0, 2, 1, -1)                   # stitch them the other way round
qyapi.sewings.remove_span(0, 2, 0)                     # take the first run back off

qyapi.generators.set_params(torso["name"], {"bust": 108.0})
# -> report says in_place / dropped_sewings, and simulation_carried

qyapi.sim.prepare()                                   # optional: settle the new shape
qyapi.sim.step(60)
qyapi.sim.read("collar")                              # the positions afterwards
```
