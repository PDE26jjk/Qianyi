"""Script surface of the Qianyi add-on (``qyapi``).

Import this module from the registered add-on package::

    import bpy, importlib            # any session, viewport or -b
    addon = next(key for key in bpy.context.preferences.addons.keys()
                 if key.split(".")[-1] == "Qianyi")
    qyapi = importlib.import_module(addon + ".qyapi")
    print(qyapi.help())              # the entry-point index
    print(qyapi.state())             # JSON-safe snapshot of the scene

The package name carries the repository the add-on was installed from
(``bl_ext.user_default.Qianyi``, ``bl_ext.blender_org.Qianyi``, ...), which is
why the key is looked up instead of written out. A session that loaded the
package by path instead, as a study notebook does, reaches the same module
under the name it loaded - ``qmyi.qyapi`` there.

This module used to publish itself as a top-level ``qyapi`` entry in
``sys.modules`` so that a client could write ``import qyapi`` without knowing
the package name. Blender reports a top-level module whose file lives inside an
extension as a policy violation, so that name is gone.

Rules this surface follows
--------------------------

* Every entry point works with no viewport, no operator, no modal handler and
  no menu. High-level calls return JSON-safe results. Only qyapi.data adds owned arrays.
* Projects and patterns are addressed by name. A call resolves the names from
  the scene data when it starts, so it works after an undo, a redo or a file
  load, which all clear the add-on's in-memory identity map.
* A write call leaves exactly one undo step, labelled with the caller's intent.
  ``qyapi.transaction`` collapses the writes inside it into one step. Read calls
  never touch the undo stack, and a session that has no window simply gets no
  undo step rather than an error.
* A call that cannot do its work raises ``qyapi.QyapiError`` and changes
  nothing; it never reports success silently and never opens a dialog.
* The surface is the model layer, and every write leaves the undo stack and the
  scene data as the editor's own tools would. It is meant to be driven in a
  session where the add-on is already registered (its startup's job); a long
  scripted *build* in a UI session rebuilds the add-on's GPU resources outside
  a draw context, which is what a background session is for.

Entry points
------------

Discovery: ``help(topic)``, ``state()``.
Undo: ``transaction(message, push=True)``.
Projects: ``qyapi.projects.list()``, ``active()``, ``create()``, ``activate()``,
``rename()``, ``remove()``, ``fabrics()``, ``fabric(name)``.
Patterns: ``qyapi.patterns.list()``, ``get()``, ``points()``, ``create()``,
``symmetry()``, ``set_point()``, ``add_point()``, ``remove_point()``, ``set_handle()``,
``add_spline_point()``, ``remove_spline_point()``, ``add_internal_line()``,
``remove_internal_line()``, ``transform()``, ``copy()``, ``detach()``,
``remove()``, ``validate()``, ``fabrics()``, ``assign_fabric()``. ``fabrics()``
here answers with names only; ``projects.fabrics()`` is the same list with each
fabric's properties.
Sewings: ``qyapi.sewings.list()``, ``of()``, ``sew()``, ``sew_at()``,
``set_color()``, ``remove()``, ``add_span()``, ``remove_span()``,
``move_span()``, ``mirror()``.
Generators: ``qyapi.generators.list()``, ``get()``, ``create()``,
``set_params()``, ``rebuild()``, ``detach()``, ``remove()``.
Components: ``qyapi.components.list()``, ``info()``, ``build()``, ``reload()``.
Simulation: ``qyapi.sim.status()``, ``prepare()``, ``step(frames)``,
``start()``, ``stop()``, ``read(patterns)``, ``reset()``.

``qyapi.help("objects")`` prints the data model, ``qyapi.help("patterns")`` the
rules for naming, copies and generated patterns, ``qyapi.help("placement")``
where a pattern's mesh is and how a garment gets onto a body,
``qyapi.help("units")`` the units, ``qyapi.help("undo")`` the undo rules and
``qyapi.help("not-offered")`` what this surface deliberately does not do. The
same text ships as ``docs/agent-api.md`` in the repository; the two are meant to
agree.

The data model, and what to do when a call is missing
-----------------------------------------------------

The surface is smaller than the add-on. When something has no entry point here,
reading and writing Blender data directly is permitted but discouraged: it
bypasses the identity map and the derived data below. If you do it, call any
surface entry point afterwards (they all refresh identities first), or
``Qianyi.model.model_data.refresh_all_uuids()`` directly. ``qyapi.help("objects")``
lists the objects and their fields.
"""

from __future__ import annotations

import inspect
import sys

import bpy
import numpy as np

from . import _address
from . import components
from . import generators
from . import patterns
from . import projects
from . import sewings
from . import sim
from . import refs
from . import data
from . import garments
from . import poses
from .errors import QyapiError
from .. import global_data
from ..model.model_data import refresh_all_uuids
from ..utilities.node_tree import get_all_node_tree

VERSION = 1

_ENTRY_POINTS = (
    ("help(topic=None)",
     "text index, or one topic: objects, patterns, placement, units, undo, not-offered",
     "topic: a topic name (str)"),
    ("state()", "JSON-safe snapshot: projects, patterns, outline validity, simulation state",
     "no arguments"),
    ("transaction(message, push=True)", "context manager; the writes inside it become one undo step",
     "message: undo label (str), push: bool"),
    ("projects.list()", "every project with the name it is addressed by and its counts",
     "no arguments"),
    ("projects.active()", "the project that calls without a project name work on",
     "no arguments"),
    ("projects.create(name=None, activate=True)",
     "make a project that is usable straight away, identities and name included",
     "name: str, activate: bool"),
    ("projects.activate(name)", "make a project the active one", "name: str"),
    ("projects.rename(name, new_name)", "rename a project; the old name stops resolving",
     "new_name: str"),
    ("projects.remove(name)", "remove a project and report what went with it",
     "name: str"),
    ("projects.fabrics(project=None)", "every fabric of the project with its properties",
     "project: name (str, optional)"),
    ("projects.fabric(name, project=None)", "one fabric by name, with its properties",
     "name: fabric name (str)"),
    ("projects.set_fabric(name, weight=None, thickness=None, friction=None, "
     "stretch=None, bending=None, color=None)",
     "change a fabric's properties; the ones left out keep their value",
     "weight: g/m^2 (float), thickness: mm (float), friction: float, "
     "membrane_n_m: [warp, weft, shear], flexural_unm: [warp, weft], see help('fabric')"),
    ("projects.convert_fabric(name, project=None)", "match the current legacy fabric in physical units",
     "name: fabric name, requires FEM_BW with GN or AOGS"),
    ("patterns.list(project=None)", "every pattern with its counts, fabric and chain",
     "project: name (str, optional)"),
    ("patterns.get(name)", "one pattern: summary, edge table and the sewings on it",
     "name: pattern name (str)"),
    ("patterns.points(name)", "the outline vertices, in millimetres",
     "name: pattern name (str)"),
    ("patterns.create(points, name=None, granularity_mm=None, fabric=None, allow_crossing=False)",
     "a closed counter-clockwise pattern from points in millimetres",
     "points: [[x, y], ...] (mm), granularity_mm: float, fabric: name (str), "
     "allow_crossing: bool"),
    ("patterns.symmetry(name, axis, side=None, project=None)", "reflect one half of a complete Sketch",
     "X: TOP or BOTTOM, Y: LEFT or RIGHT in editor space. OFF keeps the full outline."),
    ("patterns.set_point(name, index, xy, allow_crossing=False)", "move one vertex",
     "index: vertex index (int), xy: [x, y] (mm), allow_crossing: bool"),
    ("patterns.add_point(name, edge, xy, allow_crossing=False)",
     "split one straight edge with a new vertex",
     "edge: index (int) or label (str), xy: [x, y] (mm), allow_crossing: bool"),
    ("patterns.remove_point(name, index, allow_crossing=False)",
     "remove a vertex and merge the edges that met there",
     "index: vertex index (int), allow_crossing: bool"),
    ("patterns.set_handle(name, edge, which, xy=None, type=None, allow_crossing=False)",
     "set one edge handle's position and/or type",
     "which: 1 or 2 (int), xy: [x, y] (mm), type: VECTOR | FREE | ALIGNED, "
     "allow_crossing: bool"),
    ("patterns.add_spline_point(name, edge, xy, allow_crossing=False)",
     "add an interpolating control point",
     "edge: index (int) or label (str), xy: [x, y] (mm), allow_crossing: bool"),
    ("patterns.remove_spline_point(name, edge, index, allow_crossing=False)",
     "remove one control point",
     "index: control point index (int), allow_crossing: bool"),
    ("patterns.add_internal_line(name, points, is_hole=False, closed=False)",
     "add a cut from a polyline inside the outline",
     "points: [[x, y], ...] (mm), is_hole: bool, closed: bool"),
    ("patterns.remove_internal_line(name, index)", "remove a cut and its control points",
     "index: internal line index (int)"),
    ("patterns.set_pressure(name, pressure_pa)",
     "set a pattern's normal pressure for the next PDNewton simulation",
     "pressure_pa: signed pascals, positive toward the material front, zero disables"),
    ("patterns.set_simulation_state(name, state, stiffness_scale=None)",
     "set a pattern's participation state and optional stiffness multiplier",
     "state: SIMULATE | EXCLUDED | FROZEN | STIFFENED"),
    ("patterns.transform(name, anchor=None, rotation=None, grain_dir=None, collision_layer=None, mirror=None)",
     "place the pattern *in the pattern window*; the mesh does not follow",
     "anchor: [x, y] (mm), rotation/grain_dir: radians, mirror: bool "
     "(see help(\"placement\"))"),
    ("patterns.copy(name, mirror=False, anchor=None)",
     "copy the pattern as an instance or a mirror",
     "mirror: bool, anchor: [x, y] (mm)"),
    ("patterns.detach(name)",
     "give one pattern a Sketch of its own; the other members stay linked",
     "no arguments"),
    ("patterns.remove(names)", "remove patterns; a generated pattern is refused here",
     "names: one name or a list (str | list)"),
    ("patterns.validate(names=None)", "test the outlines now and report the crossing ones",
     "names: one name or a list (str | list, optional)"),
    ("patterns.fabrics()", "the project's fabric names, the same list as projects.fabrics()",
     "no arguments"),
    ("patterns.assign_fabric(name, fabric)", "give a pattern a fabric",
     "fabric: name (str)"),
    ("sewings.mirror(index, project=None)", "add a reflected seam on two symmetric patterns",
     "index: zero-based sewing index. Both sides must have distinct counterparts."),
    ("sewings.list()", "every seam with both sides, colour and stitch count",
     "no arguments"),
    ("sewings.of(pattern)", "the seams that touch one pattern",
     "pattern: pattern name (str)"),
    ("sewings.sew(edge_a, edge_b, flip=False, color=None)",
     "stitch two edges with the add-on's own one-to-one sewing; flip pairs the "
     "first edge's first point with the second edge's second",
     "edge: (pattern, index) or (pattern, label), flip: bool, color: [r, g, b]"),
    ("sewings.sew_at(pattern_a, edge_a, position_a, pattern_b, edge_b, position_b, color=None)",
     "stitch two edges from a position on each, the way a click would",
     "position: 0..1 (float)"),
    ("sewings.set_color(index, color)", "recolour one seam",
     "index: seam index (int), color: [r, g, b]"),
    ("sewings.remove(index)", "remove one seam", "index: seam index (int)"),
    ("generators.list(project=None)", "every generator with its parameters and patterns",
     "project: name (str, optional)"),
    ("generators.get(name)", "one generator, its parameter table and its patterns",
     "name: generator name (str)"),
    ("generators.create(component_id, params=None, name=None)",
     "add a generator for a component and build its patterns",
     "params: name -> value (dict), name: generator name (str)"),
    ("generators.set_params(name, params)", "set several parameters, rebuild once, report",
     "params: name -> value (dict)"),
    ("generators.rebuild(name)", "rebuild with the parameters it already has",
     "no arguments"),
    ("generators.detach(name)", "turn its patterns into ordinary patterns",
     "no arguments"),
    ("generators.remove(name)", "remove the generator and the patterns it owns",
     "no arguments"),
    ("components.libraries(project=None)", "list document roots and project bindings", "no Python execution"),
    ("components.create_library(path, name, project=None)", "explicitly create an empty library",
     "announce path and purpose before creation, ask if ambiguous"),
    ("components.bind(path, project=None, relink=None)", "bind an existing index", "relink: original ID"),
    ("components.trust(path, enable=True)", "allow local Python for this session", "only approved roots"),
    ("components.scaffold(library, component_id, project=None, template='rectangle')",
     "create a new file without overwriting", "templates: rectangle or knife_pleats"),
    ("components.preview_update(component_id, project=None)", "plan an update of all linked instances", "qualified ID"),
    ("components.reload(component_id, project=None, token=None)", "publish a reviewed update", "use preview token"),
    ("generators.arrange(name, project=None)", "apply optional initial 3D placement", "ask before any simulation"),
    ("components.list(project=None)", "every component offered, including project metadata when named",
     "project: optional tree name"),
    ("components.info(component_id)", "one component's entry",
     "component_id: id (str)"),
    ("components.build(component_id, params=None)",
     "build a component and return its outlines; the scene is untouched",
     "params: name -> value (dict)"),
    ("components.reload()", "re-read the user component folders",
     "no arguments"),
    ("sim.status()", "mode, prepared flag, engine binding, substeps, solver and last error",
     "no arguments"),
    ("sim.prepare(solver=None, parameters=None, step_h=None, *, preset=None, wind=None)",
     "validate the outlines, apply solver parameters, build the payload and bind the engine",
     "solver: name (str), parameters: managed overrides, step_h: seconds, preset: optional name, wind: optional source dictionary"),
    ("sim.step(frames=1, dt=None)", "advance the engine synchronously and return metrics",
     "frames: engine substeps (int >= 1), dt: seconds per substep (float)"),
    ("sim.start()", "start the timer-driven run a human watches",
     "no arguments"),
    ("sim.stop()", "stop that run", "no arguments"),
    ("sim.read(patterns=None)", "simulated vertex positions, local and world, as plain lists",
     "patterns: one name or a list of names (str | list)"),
    ("sim.reset()", "discard the simulated positions and go back to the rest pose",
     "no arguments"),
)

_PATTERNS = """\
Choose the workflow from the request and the existing project. Inspect state(),
patterns.list() and patterns.get() before editing. For a new one-off piece use
patterns.create(), create_from_spec() or create_many(). Alter a named panel
in place with set_point(), update_spec() for unchanged topology, or an editing
tool. Check shared sketches, symmetry and sewings. A dimension or pleat count
alone does not imply a generator. Use components for requested reusable or
adjustable designs. Ask if the target or the scope of a shared edit is unclear.
Offer initial 3D placement separately and ask before simulation.

Names.  A pattern is addressed by name. Creating one with a taken name gives it a
suffixed name (collar -> collar.001) and the answer reports both.

Copies.  patterns.copy() links the copy into the same instance list as its
source, and a geometry edit is written to every member of that list at the same
index. A copy holds the same local geometry; a mirror is expressed by the
pattern's matrix and its mesh scale, so editing a pattern that has a mirror copy
edits both. patterns.get()["chain"] lists the members.

Generated patterns. Check "generated" and generators.list(). Prefer
generators.set_params() for a single instance. Managed updates reject edits to
owned geometry or seams. A project source reload affects every linked instance
in that project. Ask before breaking links. generators.detach() keeps panels
and releases ownership. generators.remove() deletes the group.

Reading.  patterns.get() answers "which edges does this pattern have and which
seams are on them" - edge indexes, labels, kinds, endpoints, handles, lengths,
and both sides of every seam. The coordinates are a separate call,
patterns.points(), because a component with a thousand edges makes one response
large.

Edges.  pattern.edges[i] is straight, bezier or spline. A new point can only split
a straight edge: make the edge straight first, or move one of its ends.

Crossing.  Every geometry write takes allow_crossing=False. With it on, that one
call may leave an outline that crosses itself; the answer says so (validity,
crossing point, mesh_stale) and the pattern's mesh is then stale, because the mesh
stage never samples a crossing outline and a simulation will not start on one.
There is no setting behind it: the next call refuses again. A generator rebuild
is not gated by it at all - a parameter change already writes what it writes and
names the patterns it left invalid or degenerate.
"""

_OBJECT_MODEL = """\
PROJECT   one Blender node tree of type QianyiNodeTree (bpy.data.node_groups)
          .name, .patterns, .sewings, .fabrics, .generators
          reached from qyapi.state(), or by scanning bpy.data.node_groups

SKETCH    the drawn geometry of one instance chain, in the pattern's own space
          .vertices, .edges, .internal_lines
          One Sketch serves every member of a chain; patterns.detach() gives one
          pattern a Sketch of its own.

PATTERN   one pattern: its own identity and settings, and the derived data taken
          from the Sketch it reads
          .name, .sketch, .fabric, .granularity (mm), .collision_layer,
          .mesh_object, .anchor, .rotation, .grain_dir, .pressure (Pa),
          .validity_state (unknown | valid | invalid)
          .anchor and .rotation place the pattern *in the pattern window*; the
          mesh does not follow them (help("placement"))
    VERTEX         .co  (x, y)
    EDGE           .vertex_index (two indices), .handle1, .handle2,
                   .handle1_type, .handle2_type (VECTOR is a straight edge)
    INTERNAL LINE  .edges, .sketch, .is_hole (a cut inside the outline)

SEWING    one seam between two pattern edges
          .side1 and .side2, each a (edge, position on that edge in 0..1) pair
          with a reverse flag, which names the pattern it was made on: an edge
          serves its whole instance chain, so the side's own record is what says
          which member a seam joins. Plus .color.

FABRIC    .weight (g/m^2), .thickness (mm), .friction, .stretch, .bending

OBJECT    one Blender mesh object; a pattern's mesh lives here
          .qmyi_simulation_props: participate_in_simulation, collision_layer,
          is_pattern_mesh, pattern, get_simulation_vertices()
          shape keys: QYBasis (rest pose), QYSim (simulated positions, local space)
          .matrix_world is where the simulation runs it, so a pattern's mesh
          object is the pattern's placement in the scene (help("placement"))
"""

_PLACEMENT = """\
Where a pattern's mesh is, and how a garment gets onto a body.

The pattern window is a view onto the pattern's own 2D space, placed there by the
pattern's own transform: pattern.anchor (millimetres) and pattern.rotation. That
transform moves what the window draws - the outline, the points, the seam
preview - and nothing else.

The mesh is built from the pattern's own coordinates (its Sketch), so the mesh a
pattern gets when it is first generated sits where the pattern's own 2D position
puts it, with no view offset: at that moment the window and the scene agree. From
then on they are independent - patterns.transform() moves the window, and only
the mesh object's own transform moves the mesh.

The simulation runs a pattern's mesh object, so arranging a garment is arranging
those objects:

* the object's own transform is the placement - location, rotation_euler and
  scale. A mirror copy carries scale.x = -1. object.matrix_world is what the
  engine is handed, and what a viewer has to read to know where a panel is;
* the shape keys QYBasis (the rest pose) and QYSim (the simulated positions) are
  in that object's local space, and sim.prepare() hands the engine QYSim. Writing
  QYSim is therefore how a caller starts a run from a form the physics did not
  produce: put the panels where they belong, then let the solver begin there;
* give the seams room. The two panels a seam joins should start near each other
  but not on top of each other: the sewing pulls its sides together, and a
  garment that starts folded through itself stays folded;
* cloth that has to end up *on* a body has to start on it. The engine looks for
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

* a half placed with a 180 degree turn about the vertical lands on the other
  side of the centre line, so the panel that sits on the left is that half's
  *mirror* copy. What each name is on is read from the pattern names, not from
  the side it appears on, and the seams have to be made on those same members;
* a seam is made once. Sewing the same pair of edges a second time is refused
  ("that seam was refused: Sewing overlap!!!"), so a script that re-runs a build
  reads the seams it already has instead of making them again.

Fabric thickness is the shell the cloth is given, and the shipped 0.1 mm leaves
contact no room: a sleeve or a bodice then reads as the body poking through it.
1 mm to 2 mm is what keeps a garment out of the body, and raising a contact
stiffness on its own does not replace it.

Two switches are worth the time before a seam is trusted:

* the 3D viewport panel's "Seams" switch (scene.qmyi.view3d_seams) draws a line
  between every paired stitch vertex of every seam, in the seam's own colour,
  from the evaluated pattern meshes - a mispaired side shows as a long line. It
  is rebuilt when the meshes or the objects move, so it follows a rebuild;
* Blender's own Face Orientation overlay tints back faces red, which says whether
  a panel ended up inside out. It is `space.overlay.show_face_orientation` on the
  viewport, and it is the one overlay worth turning *on* while a panel is judged
  - a screenshot carries it, so the picture itself can be the evidence;
* a screenshot taken through the viewport carries Blender's own overlays - the
  wireframe and the face-orientation colours - and not the add-on's, so the seam
  preview cannot be read off one. Turn the wireframe overlay off to judge the
  cloth's shape, and judge a seam in the window itself, where it is drawn.
"""

_UNITS = """\
A pattern's own 2D space is millimetres (a vertex coordinate is a millimetre),
including pattern.granularity and the geometric tolerance the mesh stage uses.
Mesh objects, object space and world space are metres: the pattern's mesh is
built with its points divided by 1000, so 1 pattern unit is 1 mm and 1000 units
are 1 m. Fabric thickness is millimetres; fabric weight is g/m^2.
pattern.rotation and pattern.grain_dir are radians.
sim.prepare(step_h=...) and sim.step(dt=...) are seconds per engine substep.
"""

_UNDO = """\
One write call leaves one undo step, labelled "Qianyi: <message>".
A read call never touches the undo stack.
with qyapi.transaction("build the skirt"):   # every write inside is one step
    ...
Inside a transaction, do not call an operator that carries the UNDO option
(every editing operator of this add-on does): it pushes its own step and splits
the batch in two.
A session with no window cannot undo at all; a write still applies, and a
transaction is not an error there.
Simulated positions are not an edit: sim.step() and sim.reset() push no step.
"""

_NOT_OFFERED = """\
No entry point opens a menu, a popup or a file browser.
Project components are trusted Python. See docs/project-library.md for authoring.
Each sewing side uses one pattern and can contain multiple ordered spans.
No measurement source: every parameter is a number the caller supplies.
No MCP protocol layer: this surface is plain Python, written for a client that
already knows how to run a statement inside Blender.
"""

_TOPIC_TEXT = {
    "arrays": """Use data.mesh.status before reading. For pending grids or missing boundary
walks, call data.mesh.rebuild() explicitly. Read fields by name: material_xy
(mm), rest_vertices and vertices (LOCAL or WORLD m), edges, triangles,
normals, boundary_indices, adjacency, uv and matrix_world. Results are owned
copies. Write using data.mesh.write(snapshot, vertices=xyz) or write_many
rows containing owner, mesh_signature, space and only the desired fields.
Use refs.describe to distinguish instances sharing the same sketch.
data.sewing.read returns local pairs with an owner on each side.
data.mapping.build takes material XY in mm. Outside points default to rejection.
""",
    "folds": """Use patterns.set_edge_rest on an edge or sewings.set_rest on a seam.
Positive fold_angle_rad folds toward the material front. Shortening is a fraction
below 1. Zero clears a field. Read data.mesh fields angles and compress explicitly
for signed solver arrays. Apply again with sim.prepare after editing. FEM_BW
averages the three edge changes for a triangle. Rest inputs are shared across
solvers. Use GN or AOGS for folding. IBM quadratic has no fold-angle target.
""",
    "wind": """PDNewton supports OFF, MANUAL and BLENDER. Use sim.configure(wind=...)
to edit the scene, sim.prepare(wind=...) for a trial or data.simulation.set_wind(run_id,
velocity=[1, 0, 0]) for the next update. Manual velocity is world XYZ in m/s.
Use {"mode":"BLENDER","object":"Wind","scale":1} to bind one evaluated local +Z axis.
The field is global. Blender falloff, shielding and field noise are ignored.
sim.wind("run") distinguishes authored inputs, resolved velocity and last submission.
""",
    "solver": """sim.parameter_schema() lists managed names, units and ranges.
sim.presets() expands fitting_v1, free, strict and fabric_swatch. Unset fields inherit frontend defaults.
sim.check_intersections() inspects simulated surfaces without stepping. sim.contact_status()
reports clipping and sim.memory_usage() gives device buffer bytes and fractions for a run.
sim.prepare overlays the optional preset and caller values on the scene.
sim.parameters(source="run") describes the submitted block, not native readback.
After synchronization, sim.configure(run_id=token) persists the managed fields
in the scene. Save the file separately. Developer keys can survive a file load.
""",
    "runs": """sim.prepare returns a fresh run_id and ordered participants with offsets.
sim.step eagerly updates Blender. data.simulation.advance(run_id, duration_s=...,
defer=True) updates only the solver. Supply targets as participant rows plus local
vertices in metres. Move the collider for attached vertices, the panel for
fixed pins. data.simulation.read reads the solver, while sim.read reads Blender.
Use measure_fixed=True with advance to report endpoint drift of direct pins in
world mm. The final readback can be reused for writeback, including after defer.
Call data.simulation.sync(run_id) to write back or discard(run_id) to abandon.
Use sim.inspect for a JSON summary after sync, data.diagnostics.inspect for indices.
Use data.diagnostics.inspect_fixed_motion(run_id, samples) to flag fixed faces
intersecting colliders before advancing. Supply ordered (frame, targets) pairs.
poses.save/restore preserve positions and transforms without solver history.
""",
    "errors": """Catch QyapiError and read as_dict(). UNSYNCED_RESULTS requires sync or discard.
STALE_RUN requires preparation. MESH_PENDING requires a rebuild.
MESH_SIGNATURE_MISMATCH requires new sample data or explicit material mapping.
STALE_REFERENCE requires a fresh lookup. UNSUPPORTED_FEATURE is not a zero measurement.
Check affected before retrying. A transaction groups undo and cannot roll back errors.
""",
    "garments": """Use garments.validate, import_spec and export_spec for resolved v1 designs.
garments.load and save read or write only one named JSON document. Use
patterns.export_spec for native sketch, path and edge IDs. Seam sides name
one instance and ordered spans. Endpoints are [edge ID, normalized arc fraction].
Use a new project for staging. Import creates editable geometry and reports
omissions. Save the Blender file separately for poses, animation and painted data.
""",
    "objects": _OBJECT_MODEL,
    "fabric": """Use projects.fabric(name) to inspect the active mode. Set membrane_n_m
[warp, weft, shear] in N/m and flexural_unm [warp, weft] in micro-newton metres
with projects.set_fabric or create_fabric. These request physical mode and use
FEM_BW plus discrete shells GN or AOGS. extension_pct at 10 N/m and bending_length_mm
are derived. Larger extension means easier stretch. Longer bending length means
stiffer cloth at a fixed mass. Legacy stretch and bending request multiplier mode.
Use projects.convert_fabric to preserve the current legacy stiffness scale.
Call sim.prepare again after changes. Ask before starting simulation.
""",
    "patterns": _PATTERNS,
    "placement": _PLACEMENT,
    "units": _UNITS,
    "undo": _UNDO,
    "not-offered": _NOT_OFFERED,
}


def _inventory():
    """Keep the hand-written units and examples but derive signatures from real calls."""
    hints = {s.split("(")[0]: (purpose, args) for s, purpose, args in _ENTRY_POINTS}
    modules = (projects, patterns, sewings, components, generators, sim, refs, garments, poses, *data.MODULES)
    calls = {"help": help, "state": state, "transaction": transaction, "capabilities": capabilities}
    for module in modules:  # Each Python namespace owns different functions.
        prefix = module.__name__.removeprefix(__name__ + ".")
        for name, fn in vars(module).items():  # Inspect actual callables, excluding imported helpers.
            if (inspect.isfunction(fn) and fn.__module__ == module.__name__
                    and not name.startswith("_") and not name.startswith("invalidate_")):
                calls[f"{prefix}.{name}"] = fn
    result = {}
    for name, fn in calls.items():  # Build one metadata record per function.
        doc = inspect.getdoc(fn) or name
        purpose, arguments = hints.get(name, (doc.splitlines()[0], doc))
        result[name] = {"signature": name + str(inspect.signature(fn)),
                        "purpose": purpose, "arguments": arguments,
                        "layer": "B" if name.startswith("data.") else "A"}
    return result


def capabilities(require=()):
    """Describe calls and backend features. Require one field or a list of fields."""
    try:
        import Qianyi_DP as engine
    except (ImportError, OSError):
        engine = None
    solver = getattr(engine, "simulator", None)
    features = {"forces": callable(getattr(solver, "get_forces", None)),
                "residuals": callable(getattr(solver, "get_residual_metrics", None)),
                "collider_motion": callable(getattr(solver, "update_local_vertices", None)),
                "contacts": False, "physical_closure": False}
    for field in ([require] if isinstance(require, str) else require):  # Feature names are strings.
        if not features.get(field):
            raise QyapiError(f"Unavailable backend field: {field}", code="UNSUPPORTED_FEATURE",
                             entity=field, hint="Check capabilities()['backend']['features'].")
    return {"api_version": VERSION, "calls": _inventory(), "units": _UNITS,
            "topics": sorted(_TOPIC_TEXT),
            "backend": {"available": solver is not None, "version": getattr(engine, "__version__", None),
                        "module": getattr(engine, "__file__", None), "features": features}}


def help(topic=None):  # noqa: A001 - the name is the point: qyapi.help()
    """The entry-point index, or one topic of text.

    A client that can only run Python finds the whole surface from here, so the
    index carries the arguments and their units and the topics carry the parts
    of the contract that are not a call (the data model, the units, the undo
    rules).
    """
    if topic is None:
        lines = ["qyapi - script surface of the Qianyi add-on", "",
                 "A returns JSON-safe results. B adds owned arrays. No viewport required.",
                 "For drafting, see help('patterns'). Create a new panel, edit an existing one",
                 "or use a generator for requested adjustable or reusable designs.", ""]
        for item in _inventory().values():  # Format each registered call for human readers.
            lines.append(f"  qyapi.{item['signature']}")
            lines.append(f"      {item['purpose']}")
            lines.append(f"      arguments: {item['arguments']}")
        lines += ["", "topics: " + ", ".join(sorted(_TOPIC_TEXT)),
                  "  qyapi.help(\"<topic>\")"]
        return "\n".join(lines)
    key = str(topic).strip().lower().removeprefix("qyapi.")
    if key in _TOPIC_TEXT:
        return _TOPIC_TEXT[key]
    inventory = _inventory()
    if key in inventory:
        item = inventory[key]
        return f"{item['signature']}\n{item['purpose']}\n{item['arguments']}"
    raise QyapiError(f"no help topic named {topic!r}",
                     (f"known topics: {', '.join(sorted(_TOPIC_TEXT))}",
                      "call qyapi.help() for the entry-point index"))


def _jsonify(value):
    """Plain data out: no Blender object and no numpy array leaves the surface."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(key): _jsonify(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonify(item) for item in value]
    to_list = getattr(value, "to_list", None)
    if callable(to_list):
        return _jsonify(to_list())
    try:
        return [_jsonify(item) for item in value]
    except TypeError:
        # Last resort for a type this surface does not produce. Returning a
        # string keeps the result serialisable; it is not a usable handle.
        return str(value)


def _scene():
    return getattr(bpy.context, "scene", None)


def _active_project_name():
    project = _address.active_project()
    return project.name if project is not None else None


def _fabric_name(pattern):
    """The fabric's name, read without triggering the property that writes.

    ``Pattern.fabric`` assigns the default fabric when the pattern has none, so
    a snapshot must not call it: a read is not allowed to change the scene.
    """
    return _address.fabric_name(pattern)


def _pattern_state(pattern, position):
    mesh = pattern.mesh_object
    return {
        "name": pattern.name,
        "index": position,
        "vertices": len(pattern.vertices),
        "edges": len(pattern.edges),
        "internal_lines": len(pattern.internal_lines),
        "granularity_mm": float(pattern.granularity),
        "collision_layer": int(pattern.collision_layer),
        "pressure_pa": float(pattern.pressure),
        "simulation_state": str(pattern.simulation_state).lower(),
        "stiffness_scale": float(pattern.stiffness_scale),
        "fabric": _fabric_name(pattern),
        "mesh_object": mesh.name if mesh is not None else None,
        # The cached answer only: a snapshot never runs the outline test.
        "outline_validity": str(pattern.validity_state).lower(),
        "generated": int(pattern.generator_uuid) != -1,
    }


def _project_state(project):
    patterns = []
    # Loop over the collection: one summary dict per pattern is per-object work
    # on Blender data, which numpy cannot do.
    for position, pattern in enumerate(project.patterns):
        patterns.append(_pattern_state(pattern, position))
    return {
        "name": project.name,
        "pattern_count": len(project.patterns),
        "sewing_count": len(project.sewings),
        "fabric_count": len(project.fabrics),
        "generator_count": len(project.generators),
        "patterns": patterns,
    }


def state():
    """A JSON-safe snapshot of the scene, for a caller that starts cold.

    Reading this changes no data. ``outline_validity`` is the cached answer:
    ``unknown`` means the outline has not been tested since it was last edited,
    which is not the same as valid - the mesh and the simulation always test
    before they use an outline.
    """
    refresh_all_uuids()
    scene = _scene()
    projects = []
    # Loop over the node groups: one summary dict per project, per-object work.
    for project in get_all_node_tree():
        projects.append(_project_state(project))
    return _jsonify({
        "surface": {
            "module": __name__,
            "version": VERSION,
            "background": bool(bpy.app.background),
        },
        "scene": {
            "name": getattr(scene, "name", None),
            "file": bpy.data.filepath or None,
            "frame": getattr(scene, "frame_current", None),
        },
        "active_project": _active_project_name(),
        "projects": projects,
        "simulation": sim.status(),
    })


def push_undo(message):
    """Record one undo step labelled ``Qianyi: <message>``.

    Returns False when the session has no undo stack to push onto (a background
    session, or global undo switched off) - that is not an error, a script keeps
    working there.
    """
    if bpy.app.background:
        # Measured in a background session: undo itself is refused there
        # ("Operator bpy.ops.ed.undo.poll() failed, context is incorrect"), so
        # claiming a step was recorded would be a lie. The write still applies.
        return False
    preferences = getattr(bpy.context, "preferences", None)
    edit = getattr(preferences, "edit", None)
    if edit is not None and not edit.use_global_undo:
        return False
    try:
        bpy.ops.ed.undo_push(message=f"Qianyi: {message}")
        return True
    except Exception:
        return False


class transaction:
    """Group the writes inside the block into a single undo step.

        with qyapi.transaction("build the front pattern"):
            ...

    Nesting collapses: only the outermost block pushes, under its own message.
    ``push=False`` leaves the undo stack alone entirely. Nothing here changes
    how a write behaves in a session that cannot undo.
    """

    _depth = 0

    def __init__(self, message, push=True):
        self.message = message
        self.push = push

    def __enter__(self):
        transaction._depth += 1
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        transaction._depth -= 1
        if transaction._depth == 0 and self.push and exc_type is None:
            push_undo(self.message)
        return False


def end_write(message):
    """Close one write call: one undo step, unless a transaction owns the batch."""
    if transaction._depth > 0:
        return False
    return push_undo(message)


def register():
    """Nothing to publish: the surface lives at its own package path.

    The add-on is registered, and this module is imported as one of its
    sub-modules, which is all a client needs - see the module docstring for the
    two lines that find it. No global module name is created, because Blender
    reports a top-level module whose file lives inside an extension as a policy
    violation.
    """


def unregister():
    """Nothing to take back: ``register`` published no global module name."""
