"""Projects: make one, list them, choose the active one.

A project is a node tree of the add-on's own type. Creating one by hand is three
steps a caller cannot see - the tree, the identities of the project and of its
default fabric, and the name - and the second one only shows up as an assertion
inside the first pattern call. They live behind one call here.
"""

from __future__ import annotations

import bpy

from . import _address as address
from .errors import QyapiError
from ..model.qianyi_project import create_project_tree


def list():  # noqa: A001 - the surface's name for this call
    """Every project, with the name it is addressed by and its counts."""
    address.refresh()
    active = address.active_project()
    from ..utilities.node_tree import get_all_node_tree

    entries = [_entry(project) for project in get_all_node_tree()]  # loop: one dict each
    for entry in entries:  # loop: one comparison per project
        entry["active"] = active is not None and entry["name"] == active.name
    return address.jsonify({"projects": entries,
                            "active": None if active is None else active.name})


def active():
    """The project that calls without a project name work on."""
    address.refresh()
    project = address.active_project()
    if project is None:
        raise QyapiError("this scene has no project",
                         ("qyapi.projects.create() makes one",))
    return address.jsonify(_entry(project, active=True))


@address.authoring
def create(name=None, activate=True):
    """Make a project that every other call can use straight away."""
    address.refresh()
    requested = str(name) if name else "Project"
    project = create_project_tree(requested)
    address.refresh()
    if activate:
        _set_active(project)
    address.write_done(f"create project {project.name}")
    entry = _entry(project, active=activate)
    entry["requested_name"] = requested
    return address.jsonify(entry)


@address.authoring
def activate(name):
    """Make a project the one that calls without a name work on."""
    project = address.project_or_refuse(name)
    _set_active(project)
    address.write_done(f"activate project {project.name}")
    return address.jsonify(_entry(project, active=True))


@address.authoring
def rename(name, new_name):
    """Rename a project; the old name stops resolving."""
    project = address.project_or_refuse(name)
    new_name = str(new_name)
    if not new_name:
        raise QyapiError("a project needs a name")
    if new_name != name and _by_name(new_name) is not None:
        raise QyapiError(f"a project named {new_name!r} already exists",
                         ("names address projects, so they have to be unique",))
    previous = project.name
    project.name = new_name
    address.write_done(f"rename project {previous} to {new_name}")
    return address.jsonify(_entry(project, active=address.active_project() is project))


@address.authoring
def remove(name):
    """Remove a project and report what went with it."""
    from ..utilities.node_tree import get_all_node_tree
    from ..model.model_data import refresh_all_uuids

    project = address.project_or_refuse(name)
    removed = _entry(project)
    was_active = address.active_project() is project
    # A pattern's mesh object is a scene object, not part of the node tree, so
    # removing the tree alone would leave objects whose pattern is gone - and
    # every walk over the simulated objects then fails on that dangling link.
    # Taking the patterns out through the model layer deletes their meshes.
    if len(project.patterns) > 0:
        project.remove_patterns([pattern for pattern in project.patterns],
                                expand_groups=False)
    bpy.data.node_groups.remove(project)
    refresh_all_uuids()
    if was_active:
        remaining = get_all_node_tree()
        if remaining:
            _set_active(remaining[0])
    address.write_done(f"remove project {removed['name']}")
    removed["removed"] = True
    removed["projects_left"] = len(get_all_node_tree())
    return address.jsonify(removed)


def fabrics(project=None):
    """Every fabric of the project, with the properties the solver reads.

    ``patterns.fabrics()`` answers with the same list as names; this one carries
    what the engine is handed: weight (g/m^2), thickness (mm), friction, and the
    planar stretch and bending triples.
    """
    project = address.project_or_refuse(project)
    return address.jsonify({"project": project.name,
                            "fabrics": [_fabric_entry(project, fabric)
                                        for fabric in project.fabrics]})


def fabric(name, project=None):
    """One fabric by name: its properties and the patterns that wear it."""
    project = address.project_or_refuse(project)
    fabric = address.fabric_or_refuse(project, name)
    return address.jsonify(_fabric_entry(project, fabric))


@address.authoring
def set_fabric(name, weight=None, thickness=None, friction=None, stretch=None,
               bending=None, color=None, project=None, *, physical=None,
               membrane_n_m=None, flexural_unm=None):
    """Change a fabric's properties; the ones left out keep their value.

    A fabric is what the engine reads per pattern. ``thickness`` is the shell
    the cloth is given, in millimetres, and ``friction`` its contact
    coefficient: those two are what a garment that slides down or pokes through
    the body is tuned with. Weight is g/m^2. In physical mode, membrane_n_m
    is warp, weft and shear in N/m. flexural_unm is warp and weft rigidity
    in micro-newton metres. Legacy stretch and bending are scale factors.
    """
    project = address.project_or_refuse(project)
    fabric = address.fabric_or_refuse(project, name)
    changed = {}
    if weight is not None:
        changed["weight"] = _positive(weight, "weight")
    if thickness is not None:
        changed["thickness"] = _not_negative(thickness, "thickness")
    if friction is not None:
        changed["friction"] = _not_negative(friction, "friction")
    if stretch is not None:
        changed["stretch"] = _triple(stretch, "stretch")
    if bending is not None:
        changed["bending"] = _triple(bending, "bending")
    if color is not None:
        changed["color"] = _color(color)
    if physical is not None:
        changed["physical"] = physical
    if membrane_n_m is not None:
        changed["membrane_n_m"] = membrane_n_m
    if flexural_unm is not None:
        changed["flexural_unm"] = flexural_unm
    if not changed:
        raise QyapiError("no property to set",
                         ("give at least one of weight, thickness, friction, "
                          "stretch, bending, color, physical, membrane_n_m, flexural_unm",
                          "projects.fabric(name) reads the values it has now"))
    _fabric_mode(changed)
    from ..patternlib.garment import _validate_fabric, GarmentError
    try:
        _validate_fabric(name, changed)
    except GarmentError as exc:
        raise QyapiError(str(exc), entity=exc.path) from exc
    for key, value in changed.items():  # loop: one assignment per property given
        setattr(fabric, key, value)
    address.write_done(f"change fabric {fabric.name}")
    entry = _fabric_entry(project, fabric)
    entry["action"] = "set_fabric"
    entry["changed"] = {k: entry[k] for k in changed}
    return address.jsonify(entry)


# --- internals -------------------------------------------------------------

def _number(value, what):
    try:
        return float(value)
    except (TypeError, ValueError):
        raise QyapiError(f"{what} must be a number, got {value!r}")


def _positive(value, what):
    number = _number(value, what)
    if not number > 0:
        raise QyapiError(f"{what} must be positive, got {number}")
    return number


def _not_negative(value, what):
    number = _number(value, what)
    if number < 0:
        raise QyapiError(f"{what} must not be negative, got {number}")
    return number


def _triple(value, what):
    try:
        values = [float(item) for item in value]
    except (TypeError, ValueError):
        raise QyapiError(f"{what} must be three numbers, got {value!r}")
    if len(values) != 3:
        raise QyapiError(f"{what} must be three numbers, got {len(values)}")
    if any(item < 0 for item in values):
        raise QyapiError(f"{what} must not be negative")
    return values


def _color(value):
    values = _triple(value, "color")
    if any(item > 1 for item in values):
        raise QyapiError("color components run 0..1")
    return values


def _fabric_mode(properties):
    si = bool({"membrane_n_m", "flexural_unm"} & properties.keys())
    old = bool({"stretch", "bending"} & properties.keys())
    if si and old:
        raise QyapiError("Choose physical coefficients or legacy multipliers in one call")
    if si or old:
        if "physical" in properties and properties["physical"] is not si:
            raise QyapiError("Material fields conflict with the requested mode")
        properties["physical"] = si


def _fabric_entry(project, fabric):
    """One fabric's properties, plus the patterns that name it.

    The link is the pattern's own ``fabric_uuid``; ``pattern.fabric`` assigns
    the default fabric when a pattern has none, so a read must not go through it.
    """
    from .. import global_data

    patterns = []
    for pattern in project.patterns:  # loop: one identity lookup per pattern
        uuid = int(pattern.fabric_uuid)
        if uuid == -1:
            continue
        try:
            linked = global_data.get_obj_by_uuid(uuid)
        except Exception:
            continue
        if linked is fabric:
            patterns.append(pattern.name)
    return {
        "name": fabric.name,
        "weight": float(fabric.weight),
        "thickness": float(fabric.thickness),
        "friction": float(fabric.friction),
        "stretch": [float(value) for value in fabric.stretch],
        "bending": [float(value) for value in fabric.bending],
        "physical": fabric.physical,
        "membrane_n_m": [*fabric.membrane_n_m],
        "flexural_unm": [*fabric.flexural_unm],
        "extension_pct": [fabric.warp_extension, fabric.weft_extension] if fabric.physical else None,
        "bending_length_mm": [fabric.warp_length, fabric.weft_length] if fabric.physical else None,
        "color": [float(value) for value in fabric.color],
        "patterns": patterns,
    }


def _entry(project, active=None):
    if active is None:
        current = address.active_project()
        active = current is not None and current == project
    return {
        "name": project.name,
        "datablock": _datablock_key(project),
        "active": bool(active),
        "patterns": len(project.patterns),
        "sewings": len(project.sewings),
        "fabrics": len(project.fabrics),
        "generators": len(project.generators),
    }


def _datablock_key(project):
    """The node tree's own key, for a caller that has to find it in bpy.data.

    Not an address: the add-on's name property shadows the datablock name, so
    this is the only way to say what the tree is filed under.
    """
    for key, value in bpy.data.node_groups.items():  # loop: one key per tree
        if value == project:
            return key
    return None


def _by_name(name):
    from ..utilities.node_tree import get_all_node_tree

    for project in get_all_node_tree():  # loop: one comparison per project
        if project.name == name:
            return project
    return None


def _set_active(project):
    scene = getattr(bpy.context, "scene", None)
    if scene is None or getattr(scene, "qmyi", None) is None:
        raise QyapiError("this session has no scene to activate a project in")
    index = [position for position, group in enumerate(bpy.data.node_groups)
             if group == project]
    if not index:
        raise QyapiError("that project is not in this file any more")
    scene.qmyi.active_project_index = index[0]


@address.authoring
def convert_fabric(name, project=None):
    """Freeze legacy multipliers at the current FEM and hinge scales."""
    from ..model.solver_settings import resolve
    from . import sim
    import numpy as np
    sim._require_idle()
    tree = address.project_or_refuse(project)
    fabric = address.fabric_or_refuse(tree, name)
    if fabric.physical:
        return address.jsonify(_fabric_entry(tree, fabric))
    settings = resolve(bpy.context.scene.qmyi.solver).values
    if settings["constitutive_model_planar"] != 1 or settings["bending_model"] == 0:
        raise QyapiError("Physical fabrics require FEM_BW and GN or AOGS")
    u, v, shared = fabric.bending
    # The display arrow is legacy V. The fold axis is normal to the bent strip.
    membrane = np.asarray(fabric.stretch)[[1, 0, 2]] * (3.4641 * settings["base_spring_stiffness"])
    flexural = np.array([u + shared, v + shared]) * (3.e6 * settings["bending_k"])
    return set_fabric(name, project=project, membrane_n_m=membrane.tolist(),
                      flexural_unm=flexural.tolist())


@address.authoring
def create_fabric(name, project=None, **properties):
    """Create a named fabric with set_fabric units, rejecting invalid definitions before mutation."""
    from ..patternlib.garment import GarmentError, _validate_fabric
    tree = address.project_or_refuse(project)
    _fabric_mode(properties)
    if "id" in properties or "source" in properties:
        raise QyapiError("Use garment import for external identity fields")
    if name in tree.fabrics:
        raise QyapiError("Duplicate fabric name", code="NAME_CONFLICT", entity=name)
    try:
        _validate_fabric(name, dict(properties, name=name))
    except GarmentError as exc:
        raise QyapiError(str(exc),entity=exc.path) from exc
    item = tree.fabrics.add()
    try:
        item.get_temp_data()
        item.name = name
        for key, value in properties.items():  # One RNA assignment per fabric attribute.
            setattr(item,key,value)
        tree.refresh_collection_uuid(tree.fabrics)
    except Exception:
        tree.fabrics.remove(len(tree.fabrics)-1)
        tree.refresh_collection_uuid(tree.fabrics)
        raise
    address.write_done("create fabric")
    return _fabric_entry(tree,item)
