"""Patterns: create, read, edit, place, copy and remove them.

A pattern's own 2D space is millimetres. Every write checks its arguments first,
then the outline it produced, and puts the changed value back when the outline
is refused, so a call never leaves a pattern in the state it was refused for.
"""

from __future__ import annotations

import numpy as np

from . import _address as address
from .errors import QyapiError
from ..model.pattern import VALIDITY_INVALID
from ..model.pattern_mesh import mirror_pattern_uv
from ..model import symmetry as sym, symmetry_edits as edits


def _symmetric_write(pattern, action, make):
    """Publish one validated candidate as a single script write."""
    try:
        plan = make()
        result = plan.commit()
    except sym.GeometryRefused as error:
        raise QyapiError(error.reason, error.hints) from error
    address.write_done(f"{action} on {pattern.name}")
    entry = _edit_result(pattern, action)
    entry.update(result)
    entry["dropped_spans"] = len(result["lost_spans"])
    return address.jsonify(entry)


@address.authoring
def symmetry(name, axis, side=None, project=None):
    """Enable X (top/bottom), Y (left/right), or turn symmetry OFF."""
    pattern = address.pattern_or_refuse(address.project_or_refuse(project), name)
    axis = str(axis).upper()
    if axis == 'OFF':
        if sym.enabled(pattern):
            try:
                sym.check_lock(pattern)
            except sym.GeometryRefused as exc:
                raise QyapiError(exc.reason, exc.hints) from exc
            pattern.sketch.symmetry_axis = 'OFF'
            address.write_done(f"disable symmetry on {name}")
        return address.jsonify(_edit_result(pattern, "symmetry"))
    valid = {'X': ('BOTTOM', 'TOP'), 'Y': ('LEFT', 'RIGHT')}
    choice = str(side).upper()
    if axis not in valid or choice not in valid[axis]:
        raise QyapiError("Choose X with TOP/BOTTOM or Y with LEFT/RIGHT")
    sign = 1 if choice == valid[axis][1] else -1
    if axis == 'Y' and pattern.is_mirror:
        sign *= -1
    return _symmetric_write(pattern, "symmetry", lambda: sym.Plan(pattern, axis).rebuild(sign))


def list(project=None):  # noqa: A001 - the surface's name for this call
    """Every pattern of the project, with its counts and whether it is generated."""
    project = address.project_or_refuse(project)
    patterns = []
    for position, pattern in enumerate(project.patterns):  # loop: one dict per pattern
        patterns.append(_summary(pattern, position))
    return address.jsonify({"project": project.name, "patterns": patterns})


def get(name, project=None):
    """One pattern: its summary, its edge table and the sewings that touch it."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    entry = _summary(pattern, None)
    entry.update({
        "anchor": [float(pattern.anchor[0]), float(pattern.anchor[1])],
        "rotation_rad": float(pattern.rotation),
        "grain_dir_rad": float(pattern.grain_dir),
        "mirror": bool(pattern.is_mirror),
        "edges": _edge_table(pattern),
        "sewings": address.sewing_entries(project, pattern),
    })
    return address.jsonify(entry)


def points(name, project=None):
    """The pattern's outline vertices, in millimetres, in vertex order."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    values = [[float(vertex.co[0]), float(vertex.co[1])] for vertex in pattern.vertices]
    return address.jsonify({"pattern": pattern.name, "count": len(values), "points": values})


@address.authoring
def create(points, name=None, granularity_mm=None, fabric=None, allow_crossing=False,
           project=None):
    """Create a closed, counter-clockwise pattern from points in millimetres.

    The loop is closed here: there is no open-pattern form. ``granularity_mm`` is
    the sampling ceiling, and ``fabric`` is a fabric name or None for the
    project's default. A name that is taken gets the add-on's suffix.
    ``allow_crossing`` lets this one call store an outline that crosses itself;
    such a pattern gets no mesh until the outline is fixed.
    """
    project = address.project_or_refuse(project)
    outline = address.clean_points(points)
    granularity = (float(granularity_mm) if granularity_mm is not None
                   else float(address.DEFAULT_GRANULARITY_MM))
    if not granularity > 0:
        raise QyapiError(f"granularity must be positive, got {granularity}")
    if not allow_crossing:
        address.check_outline(outline, granularity, "that outline")
    fabric_object = address.fabric_or_refuse(project, fabric)

    pattern = project.add_pattern()
    requested = pattern.name if name is None else str(name)
    pattern.name = address.unique_name(project, requested)
    for index, point in enumerate(outline):  # loop: one vertex object per point
        pattern.add_vertex(point)
    for index in range(len(outline)):  # loop: one edge object per segment
        pattern.add_edge(index, (index + 1) % len(outline), update=False)
    pattern.granularity = granularity
    pattern.fabric = fabric_object
    pattern.ensure_edge_ccw()
    pattern.generate_mesh()
    if pattern.mesh_object is None:
        if not allow_crossing:
            # The mesh stage refused what the quick check accepted: leave
            # nothing behind rather than a pattern without a mesh.
            project.remove_patterns([pattern], expand_groups=False)
            raise QyapiError("the mesh stage refused that outline",
                             ("a crossing or degenerate outline is never meshed",))
        # Allowed: the pattern stays without a mesh until its outline is fixed.

    address.write_done(f"create pattern {pattern.name}")
    entry = _summary(pattern, len(project.patterns) - 1)
    entry["requested_name"] = requested
    return address.jsonify(entry)


@address.authoring
def set_point(name, index, xy, allow_crossing=False, project=None):
    """Move one of the pattern's vertices, in millimetres."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    index = _vertex_index(pattern, index)
    point = address.clean_point(xy, "the new position")
    if sym.enabled(pattern):
        v = pattern.vertices[index]
        return _symmetric_write(pattern, "set_point", lambda: edits.move(
            pattern, [v.global_uuid], np.asarray(point) - v.co[:], 0))
    previous = _vertex_co(pattern, index)
    members = _chain_members(pattern)
    if not allow_crossing:
        address.check_outline(_proposed_vertices(pattern, index, point),
                              pattern.granularity, "moving that point")
    _write_all(members, lambda member: _set_vertex(member, index, point))
    error = _finish(project, pattern, members,
                    restore=lambda member: _set_vertex(member, index, previous),
                    allow_crossing=allow_crossing)
    address.write_done(f"move a point of {pattern.name}")
    return address.jsonify(_edit_result(pattern, "set_point", error))


@address.authoring
def add_point(name, edge, xy, allow_crossing=False, project=None):
    """Split one straight edge with a new vertex, in millimetres."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    edge_object, edge_index = address.edge_or_refuse(pattern, edge)
    if edge_object.kind != "straight":
        raise QyapiError(f"edge {edge_index} of {pattern.name!r} is a {edge_object.kind} edge",
                         ("only a straight edge can take a new point",
                          "make it straight first, or move one of its ends"))
    point = address.clean_point(xy, "the new point")
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "add_point", lambda: edits.on_edge(
            pattern, edge_object.global_uuid, np.asarray(point))[0])
    members = _chain_members(pattern)
    boundary = _boundary_points(pattern)
    boundary.insert(edge_index + 1, point)
    if not allow_crossing:
        address.check_outline(boundary, pattern.granularity, "splitting that edge")
    _write_all(members, lambda member: _split_edge(member, edge_index, point))
    error = _finish(project, pattern, members, allow_crossing=allow_crossing)
    address.write_done(f"add a point to {pattern.name}")
    from .refs import _ref
    entry = _edit_result(pattern, "add_point", error)
    entry["split"] = [_ref(project, "edge", pattern.edges[i], pattern)
                      for i in (edge_index, edge_index + 1)]  # Two RNA edge records.
    return address.jsonify(entry)


@address.authoring
def remove_point(name, index, allow_crossing=False, project=None):
    """Remove one vertex and merge the two edges that met there.

    The surviving edge keeps its identity, so a sewing on it stays; only spans on
    the edge that goes away are dropped and counted in the result.
    """
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    index = _vertex_index(pattern, index)
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "remove_point", lambda: edits.remove_points(
            pattern, [pattern.vertices[index].global_uuid]))
    if len(pattern.edges) - 1 < 3:
        raise QyapiError(f"{pattern.name!r} would be left with fewer than three edges")
    previous_edge, next_edge, previous_index, next_index = _edges_at_vertex(pattern, index)
    if previous_edge.shortening != next_edge.shortening:
        raise QyapiError("Resolve different shortening values before merging", code="REST_CONFLICT")
    for line in pattern.internal_lines:  # loop: internal lines have their own indices
        for edge in line.edges:
            if index in (int(edge.vertex_index[0]), int(edge.vertex_index[1])):
                raise QyapiError("an internal line uses that point",
                                 ("remove the internal line first",))
    boundary = _boundary_points(pattern)
    del boundary[next_index if next_index < len(boundary) else previous_index]
    if not allow_crossing:
        address.check_outline(boundary, pattern.granularity, "merging those edges")

    removed = {pattern.edges[next_index].global_uuid}
    from .refs import _ref
    merged = {"removed": _ref(project, "edge", next_edge, pattern),
              "retained": _ref(project, "edge", previous_edge, pattern)}
    members = _chain_members(pattern)
    _write_all(members, lambda member: _merge_vertex(member, index))
    error = _finish(project, pattern, members, allow_crossing=allow_crossing)
    dropped = project.drop_spans_on_edges(removed)
    address.write_done(f"remove a point of {pattern.name}")
    entry = _edit_result(pattern, "remove_point", error)
    entry["merged"] = merged
    entry["dropped_sewings"] = 0
    entry["dropped_spans"] = len(dropped)
    entry["removed_spans"] = dropped
    return address.jsonify(entry)


@address.authoring
def set_handle(name, edge, which, xy=None, type=None, allow_crossing=False,
               project=None):
    """Set one handle of one edge: its position in millimetres and/or its type."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    edge_object, edge_index = address.edge_or_refuse(pattern, edge)
    which = int(which)
    if which not in (1, 2):
        raise QyapiError(f"a handle is 1 or 2, got {which}")
    handle = edge_object.handle1 if which == 1 else edge_object.handle2
    previous = {"co": (float(handle.co[0]), float(handle.co[1])),
                "type": (edge_object.handle1_type if which == 1
                         else edge_object.handle2_type)}
    point = None if xy is None else address.clean_point(xy, "the handle")
    if type is not None and type not in ("VECTOR", "FREE", "ALIGNED"):
        raise QyapiError(f"unknown handle type {type!r}",
                         ("types: VECTOR (straight), FREE, ALIGNED",))
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "set_handle", lambda: edits.on_edge(
            pattern, edge_object.global_uuid, point, which=which, kind=type)[0])
    members = _chain_members(pattern)

    def write(member):
        target = member.edges[edge_index]
        handle_of = target.handle1 if which == 1 else target.handle2
        if point is not None:
            handle_of.co = point
        if type is not None:
            if which == 1:
                target.handle1_type = type
            else:
                target.handle2_type = type
        target.need_update_points = True

    def restore(member):
        target = member.edges[edge_index]
        handle_of = target.handle1 if which == 1 else target.handle2
        handle_of.co = previous["co"]
        if which == 1:
            target.handle1_type = previous["type"]
        else:
            target.handle2_type = previous["type"]
        target.need_update_points = True

    _write_all(members, write)
    error = _finish(project, pattern, members, restore=restore,
                    allow_crossing=allow_crossing)
    address.write_done(f"set a handle of {pattern.name}")
    return address.jsonify(_edit_result(pattern, "set_handle", error))


@address.authoring
def add_spline_point(name, edge, xy, allow_crossing=False, project=None):
    """Add an interpolating control point to an edge, in millimetres."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    edge_object, edge_index = address.edge_or_refuse(pattern, edge)
    point = address.clean_point(xy, "the control point")
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "add_spline_point", lambda: edits.on_edge(
            pattern, edge_object.global_uuid, point, spline=True)[0])
    members = _chain_members(pattern)
    _write_all(members, lambda member: _add_spline_point(member, edge_index, point))
    error = _finish(project, pattern, members,
                    restore=lambda member: _drop_spline_point(member, edge_index, None),
                    allow_crossing=allow_crossing)
    address.write_done(f"add a spline point to {pattern.name}")
    return address.jsonify(_edit_result(pattern, "add_spline_point", error))


@address.authoring
def remove_spline_point(name, edge, index, allow_crossing=False, project=None):
    """Remove one interpolating control point from an edge."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    edge_object, edge_index = address.edge_or_refuse(pattern, edge)
    index = int(index)
    if not 0 <= index < len(edge_object.spline_points):
        raise QyapiError(f"that edge has {len(edge_object.spline_points)} control points",
                         (f"index {index} is out of range",))
    previous = (float(edge_object.spline_points[index].co[0]),
                float(edge_object.spline_points[index].co[1]))
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "remove_spline_point", lambda: edits.on_edge(
            pattern, edge_object.global_uuid, remove=index)[0])
    members = _chain_members(pattern)
    _write_all(members, lambda member: _drop_spline_point(member, edge_index, index))
    error = _finish(project, pattern, members,
                    restore=lambda member: _add_spline_point(member, edge_index,
                                                             previous, at=index),
                    allow_crossing=allow_crossing)
    address.write_done(f"remove a spline point of {pattern.name}")
    return address.jsonify(_edit_result(pattern, "remove_spline_point", error))


@address.authoring
def add_internal_line(name, points, is_hole=False, closed=False, project=None):
    """Add an internal line (a cut) from a polyline inside the outline, in millimetres."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    values = [address.clean_point(value, f"points[{index}]")
              for index, value in enumerate(points)]  # loop: one pair per point
    if len(values) < 2:
        raise QyapiError("an internal line needs at least two points")
    segments = []
    # Built by hand: this module's own `list` shadows the builtin one, so the
    # builtin is not available here.
    for index, start in enumerate(values):  # loop: one curve piece per segment
        if index + 1 < len(values):
            end = values[index + 1]
        elif closed:
            end = values[0]
        else:
            break
        segments.append({"p0": start, "p1": end, "h1": (0.0, 0.0), "h2": (0.0, 0.0),
                         "h1_type": "VECTOR", "h2_type": "VECTOR"})
    if address.degenerate_pair(values, pattern.granularity) is not None:
        raise QyapiError("that internal line has two points on top of each other",
                         ("move them apart",))
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "add_internal_line", lambda: edits.add_lines(
            pattern, [(segments, bool(closed), bool(is_hole))])[0])
    members = _chain_members(pattern)

    def write(member):
        line = member.add_internal_line(segments, is_loop=bool(closed))
        line.is_hole = bool(is_hole)
        # The line lives in the pattern's Sketch, so one call wrote it for the
        # whole instance chain; the Sketch builds each member's mesh.
        member.require_sketch().rebuild_meshes()

    _write_all(members, write)
    address.write_done(f"add an internal line to {pattern.name}")
    entry = _edit_result(pattern, "add_internal_line")
    entry["internal_lines"] = len(pattern.internal_lines)
    return address.jsonify(entry)


@address.authoring
def remove_internal_line(name, index, project=None):
    """Remove one internal line and the control points it owned."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    index = int(index)
    if not 0 <= index < len(pattern.internal_lines):
        raise QyapiError(f"pattern {pattern.name!r} has {len(pattern.internal_lines)} "
                         f"internal lines",
                         (f"index {index} is out of range",))
    members = _chain_members(pattern)
    if sym.enabled(pattern):
        return _symmetric_write(pattern, "remove_internal_line", lambda: edits.remove_line(pattern, index))
    lost_rest = [edge.global_uuid for edge in pattern.internal_lines[index].edges
                 if edge.fold_angle or edge.shortening]
    removed = {edge.global_uuid for edge in pattern.internal_lines[index].edges}
    _write_all(members, lambda member: _drop_internal_line(member, index))
    dropped = project.drop_spans_on_edges(removed)
    address.write_done(f"remove an internal line of {pattern.name}")
    entry = _edit_result(pattern, "remove_internal_line")
    entry["removed_rest_edges"] = lost_rest
    entry["dropped_spans"] = len(dropped)
    entry["removed_spans"] = dropped
    entry["internal_lines"] = len(pattern.internal_lines)
    return address.jsonify(entry)


@address.authoring
def set_pressure(name, pressure_pa, project=None):
    """Set one panel's signed normal pressure for the next PDNewton run."""
    pattern = address.pattern_or_refuse(address.project_or_refuse(project), name)
    try:
        value = float(pressure_pa)
    except (TypeError, ValueError, OverflowError) as exc:
        raise QyapiError("pressure must be a finite number in pascals") from exc
    if not np.isfinite(value) or abs(value) > float(np.finfo(np.float32).max):
        raise QyapiError("pressure must be a finite number in pascals")
    pattern.pressure = value
    address.write_done(f"set pressure on {pattern.name}")
    return address.jsonify(_edit_result(pattern, "set_pressure"))


@address.authoring
def set_simulation_state(name, state, stiffness_scale=None, project=None):
    """Set simulate, excluded, frozen or stiffened state for one pattern."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    value = str(state).upper()
    if value not in {"SIMULATE", "EXCLUDED", "FROZEN", "STIFFENED"}:
        raise QyapiError("state must be SIMULATE, EXCLUDED, FROZEN or STIFFENED")
    if stiffness_scale is not None:
        value_scale = float(stiffness_scale)
        if not np.isfinite(value_scale) or value_scale < 1.0 or value_scale > 100.0:
            raise QyapiError("stiffness_scale must be finite and in [1, 100]")
    pattern.simulation_state = value
    if stiffness_scale is not None:
        pattern.stiffness_scale = value_scale
    address.write_done(f"set simulation state on {pattern.name}")
    return address.jsonify(_edit_result(pattern, "set_simulation_state"))


@address.authoring
def transform(name, anchor=None, rotation=None, grain_dir=None, collision_layer=None,
              mirror=None, project=None):
    """Place the pattern: anchor (millimetres), angles (radians), layer and mirror."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    if anchor is not None:
        pattern.anchor = address.clean_point(anchor, "the anchor")
    if rotation is not None:
        pattern.rotation = float(rotation)
    if grain_dir is not None:
        pattern.grain_dir = float(grain_dir)
    if collision_layer is not None:
        pattern.collision_layer = int(collision_layer)
    if mirror is not None:
        wanted = bool(mirror)
        if wanted != bool(pattern.is_mirror):
            # The flag mirrors the object, not the geometry, so nothing rebuilds
            # the mesh here: the UV is mirrored at this moment, the way the seed
            # mirrors it for a pattern that is meshed after the flag was set.
            if pattern.mesh_object is not None:
                mirror_pattern_uv(pattern.mesh_object.data)
        pattern.is_mirror = wanted
        pattern.generate_mesh()
    address.write_done(f"place pattern {pattern.name}")
    return address.jsonify(_edit_result(pattern, "transform"))


@address.authoring
def copy(name, mirror=False, anchor=None, project=None):
    """Copy the pattern as an instance (or a mirror) at an anchor, in millimetres."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    if anchor is not None:
        anchor = address.clean_point(anchor, "the anchor")
    new_pattern = pattern.copy_pattern(as_instance=True, mirror=bool(mirror),
                                       project=project, anchor=anchor)
    address.write_done(f"copy pattern {pattern.name}")
    entry = _summary(new_pattern, len(project.patterns) - 1)
    entry["source"] = pattern.name
    return address.jsonify(entry)


@address.authoring
def remove(names, project=None):
    """Remove patterns and report what went with them."""
    project = address.project_or_refuse(project)
    if isinstance(names, str):
        names = [names]
    targets = [address.pattern_or_refuse(project, name) for name in names]
    for pattern in targets:  # loop: one generator check per pattern
        if int(pattern.generator_uuid) != -1:
            raise QyapiError(
                f"{pattern.name!r} comes from a generator, and removing it would "
                f"take its whole group",
                ("qyapi.generators.detach() turns the group into ordinary patterns",
                 "qyapi.generators.remove() removes the group"))
    before = len(project.sewings)
    removed = [pattern.name for pattern in targets]
    project.remove_patterns(targets, expand_groups=False)
    after = len(project.sewings)
    address.write_done(f"remove pattern(s) {', '.join(removed) or '(none)'}")
    return address.jsonify({"removed": removed, "dropped_sewings": before - after,
                            "patterns_left": len(project.patterns)})


@address.authoring
def detach(name, project=None):
    """Give one pattern a Sketch of its own, leaving the other members together.

    A chain reads one Sketch, so its members cannot hold different geometry; a
    pattern that is to be edited on its own is detached first. The pattern keeps the
    shape the chain has now, and the members that stayed linked keep reading the
    Sketch they had.
    """
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    was_linked = len(pattern.sketch_members()) > 1
    if was_linked:
        from . import sim
        sim._require_idle()
    report = pattern.detach()
    if was_linked:
        sim._discard_payload()
        address.refresh()
    address.write_done(f"detach pattern {pattern.name}")
    return address.jsonify(report)


def validate(names=None, project=None):
    """Test the outlines now and report the ones that cross themselves."""
    project = address.project_or_refuse(project)
    if names is None:
        targets = [pattern for pattern in project.patterns]
    elif isinstance(names, str):
        targets = [address.pattern_or_refuse(project, names)]
    else:
        targets = [address.pattern_or_refuse(project, name) for name in names]
    result = []
    for pattern in targets:  # loop: one outline test per pattern
        state = pattern.validate(force=True)
        crossing = pattern.invalid_point
        result.append({
            "pattern": pattern.name,
            "valid": state != VALIDITY_INVALID,
            "crossing": None if crossing is None
            else [float(crossing[0]), float(crossing[1])],
        })
    return address.jsonify({"patterns": result})


def fabrics(project=None):
    """The project's fabric names.

    The names are kept here because a caller that is assigning a fabric looks
    next to ``assign_fabric``; the list and the properties behind it are
    ``projects.fabrics()``.
    """
    from . import projects as project_api

    project = address.project_or_refuse(project)
    entries = project_api.fabrics(project.name)["fabrics"]
    return address.jsonify({"project": project.name,
                            "fabrics": [entry["name"] for entry in entries]})


@address.authoring
def assign_fabric(name, fabric, project=None):
    """Give a pattern a fabric by name."""
    project = address.project_or_refuse(project)
    pattern = address.pattern_or_refuse(project, name)
    pattern.fabric = address.fabric_or_refuse(project, fabric)
    address.write_done(f"assign a fabric to {pattern.name}")
    entry = _edit_result(pattern, "assign_fabric")
    entry["fabric"] = address.fabric_name(pattern)
    return address.jsonify(entry)


# --- internals -------------------------------------------------------------

def _summary(pattern, position):
    mesh = pattern.mesh_object
    sketch = pattern.sketch
    entry = {
        "name": pattern.name,
        "index": position,
        "ref": {"project_id": pattern.project.global_uuid, "kind": "pattern", "id": pattern.global_uuid},
        # The two layers: the Sketch a pattern reads its geometry from, and this
        # pattern's own derived state. A chain reports one Sketch and one entry
        # per member.
        "sketch": sketch.name if sketch is not None else None,
        "symmetry_axis": sketch.symmetry_axis if sketch else 'OFF',
        "symmetry_offset_mm": sketch.symmetry_offset if sketch and sketch.symmetry_axis != 'OFF' else None,
        "vertices": len(pattern.vertices),
        "edges": len(pattern.edges),
        "internal_lines": len(pattern.internal_lines),
        "granularity_mm": float(pattern.granularity),
        "collision_layer": int(pattern.collision_layer),
        "pressure_pa": float(pattern.pressure),
        "simulation_state": str(pattern.simulation_state).lower(),
        "stiffness_scale": float(pattern.stiffness_scale),
        "fabric": address.fabric_name(pattern),
        "mesh_object": mesh.name if mesh is not None else None,
        "mesh_vertices": len(mesh.data.vertices) if mesh is not None else 0,
        "generated": int(pattern.generator_uuid) != -1,
        "chain": [member.name for member in address.chain_of(pattern)],
    }
    entry.update(address.outline_report(pattern))
    return entry


def _edge_table(pattern):
    table = []
    for index, edge in enumerate(pattern.edges):  # loop: one dict per edge
        handles = len(edge.handles)
        table.append({
            "index": index,
            "label": edge.name or None,
            "kind": edge.kind,
            "v0": int(edge.vertex_index[0]),
            "v1": int(edge.vertex_index[1]),
            "p0": [float(edge.vertex0.co[0]), float(edge.vertex0.co[1])],
            "p1": [float(edge.vertex1.co[0]), float(edge.vertex1.co[1])],
            "handle1": None if handles < 1 else [float(edge.handle1.co[0]),
                                                 float(edge.handle1.co[1])],
            "handle2": None if handles < 2 else [float(edge.handle2.co[0]),
                                                 float(edge.handle2.co[1])],
            "handle1_type": edge.handle1_type,
            "handle2_type": edge.handle2_type,
            "spline_points": len(edge.spline_points),
            "length_mm": float(edge.length),
        })
    return table


def _vertex_index(pattern, index):
    index = int(index)
    if not 0 <= index < len(pattern.vertices):
        raise QyapiError(f"pattern {pattern.name!r} has {len(pattern.vertices)} vertices",
                         (f"index {index} is out of range",))
    return index


def _vertex_co(pattern, index):
    vertex = pattern.vertices[index]
    return (float(vertex.co[0]), float(vertex.co[1]))


def _boundary_points(pattern):
    """The outline as the edge list walks it: each edge's start point."""
    return [_vertex_co(pattern, int(edge.vertex_index[0])) for edge in pattern.edges]


def _proposed_vertices(pattern, index, point):
    values = [_vertex_co(pattern, position)
              for position in range(len(pattern.vertices))]  # loop: one pair per vertex
    values[index] = point
    return values


def _chain_members(pattern):
    """The pattern and the copies that share its Sketch.

    There is nothing to compare: a chain holds one Sketch, so its members cannot
    hold different geometry. `members` is still the list every caller needs, for
    the derived work each member does for itself.
    """
    return address.chain_of(pattern)


def _write_all(members, write):
    """Write one chain's edit - once.

    Every member reads the same Sketch, so one write reaches all of them. The
    name is kept because the callers read as "this edit reaches the whole
    chain", which is what it does; the members rebuild their own samples and
    meshes afterwards, in `_finish`.
    """
    write(members[0])


def _refresh(pattern):
    pattern.mark_geometry_changed()


def _outline_error(pattern):
    """Why the pattern's outline is unusable now, or None."""
    if pattern.validate(force=True) == VALIDITY_INVALID:
        crossing = pattern.invalid_point
        where = "" if crossing is None else f" near ({crossing[0]:.3f}, {crossing[1]:.3f})"
        return QyapiError(f"the outline would cross itself{where}",
                          ("the edit was put back",))
    close = address.degenerate_pair(_boundary_points(pattern), pattern.granularity)
    if close is not None:
        closest, limit = close
        return QyapiError(
            f"the outline would put two points {closest:.3f} mm apart, below the "
            f"{limit:.3f} mm mesh tolerance",
            ("the edit was put back",))
    return None


def _finish(project, pattern, members, restore=None, allow_crossing=False):
    """Test what was written, then build the meshes - or report and keep it.

    With ``allow_crossing`` the outline test still runs, but a crossing outline
    is kept and reported instead of put back, and the meshes are not built: the
    mesh stage refuses a crossing outline anyway, so the patterns keep theirs.
    """
    for member in members:  # loop: the derived data of every copy
        _refresh(member)
    error = _outline_error(pattern)
    if error is not None:
        if allow_crossing:
            return error
        if restore is not None:
            _write_all(members, restore)
            for member in members:
                _refresh(member)
        raise error
    for member in members:
        member.generate_mesh()
    return None


def _edit_result(pattern, action, error=None):
    entry = _summary(pattern, None)
    entry["action"] = action
    if error is not None:
        entry["allowed_crossing"] = True
        entry["warning"] = str(error)
    return entry


def _set_vertex(pattern, index, point):
    pattern.vertices[index].co = point


def _split_edge(pattern, edge_index, point):
    edge = pattern.edges[edge_index]
    end_index = int(edge.vertex_index[1])
    new_index = pattern.add_vertex(point)
    edge.vertex_index[1] = new_index
    new_edge = pattern.edges.add()
    new_edge.get_temp_data()
    new_edge.copy_rest(pattern.edges[edge_index])
    new_edge.vertex_index[0] = new_index
    new_edge.vertex_index[1] = end_index
    new_edge.set_curve("straight")
    # Append then move: removing and rewriting the list would give every edge a
    # new identity and break the sewings that point at them.
    pattern.edges.move(len(pattern.edges) - 1, edge_index + 1)
    pattern.refresh_collection_uuid(pattern.edges)


def _edges_at_vertex(pattern, index):
    """The edge ending at `index` and the one starting there."""
    previous = next_edge = None
    previous_index = next_index = None
    for position, edge in enumerate(pattern.edges):  # loop: one look per edge
        if int(edge.vertex_index[1]) == index and previous is None:
            previous, previous_index = edge, position
        if int(edge.vertex_index[0]) == index and next_edge is None:
            next_edge, next_index = edge, position
    if previous is None or next_edge is None:
        raise QyapiError(f"the point is not on the outline of {pattern.name!r}",
                         ("a point joins exactly two edges in a closed outline",))
    if previous is next_edge:
        raise QyapiError("that pattern is too small to lose a point")
    return previous, next_edge, previous_index, next_index


def _merge_vertex(pattern, index):
    previous, next_edge, previous_index, next_index = _edges_at_vertex(pattern, index)
    new_end = int(next_edge.vertex_index[1])
    previous.vertex_index[1] = new_end
    previous.set_curve("straight")
    pattern.edges.remove(next_index)
    pattern.vertices.remove(index)
    for edge in pattern.edges:  # loop: one index fix per edge
        _shift_index(edge, index)
    for line in pattern.internal_lines:  # loop: internal lines carry indices too
        for edge in line.edges:
            _shift_index(edge, index)
    pattern.refresh_collection_uuid(pattern.edges)
    pattern.refresh_collection_uuid(pattern.vertices)


def _shift_index(edge, removed_index):
    for slot in (0, 1):  # loop: the two ends of one edge
        if int(edge.vertex_index[slot]) > removed_index:
            edge.vertex_index[slot] = int(edge.vertex_index[slot]) - 1


def _add_spline_point(pattern, edge_index, point, at=None):
    edge = pattern.edges[edge_index]
    if at is None:
        control = edge.spline_points.add()
    else:
        control = edge.spline_points.add()
        position = len(edge.spline_points) - 1
        edge.spline_points.move(position, int(at))
    control.get_temp_data()
    control.co = point
    edge.need_update_points = True
    # Adding retires the wrappers the collection handed out before, so the map
    # has to name the ones it holds now: a pick reads a control point back by
    # its identity.
    edge.refresh_collection_uuid(edge.spline_points)


def _drop_spline_point(pattern, edge_index, index):
    edge = pattern.edges[edge_index]
    if index is None:
        index = len(edge.spline_points) - 1
    if 0 <= index < len(edge.spline_points):
        edge.spline_points.remove(index)
    edge.need_update_points = True
    edge.refresh_collection_uuid(edge.spline_points)


def _drop_internal_line(pattern, index):
    line = pattern.internal_lines[index]
    used = set()
    for edge in line.edges:  # loop: one pair of indices per internal edge
        used.add(int(edge.vertex_index[0]))
        used.add(int(edge.vertex_index[1]))
    pattern.internal_lines.remove(index)
    removable = sorted((position for position in used
                        if _vertex_is_orphan(pattern, position)), reverse=True)
    for position in removable:  # loop: RNA removal is per item and descending
        pattern.vertices.remove(position)
        for edge in pattern.edges:
            _shift_index(edge, position)
        for other in pattern.internal_lines:
            for edge in other.edges:
                _shift_index(edge, position)
    pattern.refresh_collection_uuid(pattern.vertices)
    pattern.refresh_collection_uuid(pattern.edges)
    pattern.mark_geometry_changed()
    # The line lived in the pattern's Sketch, so its removal is one edit for the
    # whole instance chain: the Sketch builds each member's mesh.
    pattern.require_sketch().rebuild_meshes()


def _vertex_is_orphan(pattern, index):
    """Whether only an internal line used this vertex."""
    for edge in pattern.edges:  # loop: one look per boundary edge
        if index in (int(edge.vertex_index[0]), int(edge.vertex_index[1])):
            return False
    return True


def _tool(pattern, project, action, apply):
    from . import sim
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree, pattern)
    if p.generator_uuid != -1:
        raise QyapiError("Detach the generator before editing this pattern",entity=p.name)
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first", code="RUN_ACTIVE")
    try:
        report = apply(p)
    except (ValueError, IndexError, RuntimeError, TypeError) as exc:
        raise QyapiError(str(exc), getattr(exc,"hints",()),code="GEOMETRY_REFUSED",entity=pattern) from exc
    sim._discard_payload()
    address.refresh()
    address.write_done(action)
    return address.jsonify(report)


@address.authoring
def divide(name, edges, *, parts=None, distance_mm=None, cuts=1, reverse=False, project=None):
    """Divide outline edges by parts or distance in mm using the editor's seam remapping."""
    from ..operators._2d_divide_edge import divide_edges
    return _tool(name,project,"divide edges",lambda p: divide_edges(
        p, [address.edge_or_refuse(p,e)[1] for e in edges], parts=parts,
        distance=distance_mm, cuts=cuts, reverse=reverse))


@address.authoring
def corner(name, vertices, radius_mm, mode="ROUND", merge=False, project=None):
    """Round, chamfer or hollow outline vertices with a radius in mm."""
    from ..operators._2d_corner import corner_vertices, CORNER_MODES
    if mode not in CORNER_MODES or not np.isfinite(radius_mm) or radius_mm <= 0:
        raise QyapiError("Invalid corner mode or radius")
    return _tool(name,project,"corner vertices",lambda p: corner_vertices(
        p,[_vertex_index(p,i) for i in vertices],radius=radius_mm,mode=mode,merge=merge))


@address.authoring
def fan(name, pivot, target, angle_rad, project=None):
    """Open a fan between material points in mm through a positive angle in radians."""
    from ..operators._2d_fan import pivot_fan
    if not np.isfinite(angle_rad):
        raise QyapiError("Expected a finite angle in radians")
    return _tool(name,project,"open fan",lambda p: pivot_fan(
        p,address.clean_point(pivot,"pivot"),address.clean_point(target,"target"),angle=angle_rad))


@address.authoring
def cut(name, line, *, sew=False, project=None):
    """Cut at the zero-based internal line index. Optionally sew the resulting edges."""
    from ..operators._2d_cut_along_line import cut_pattern
    def apply(p):
        if not 0 <= line < len(p.internal_lines):
            raise QyapiError("Unknown internal line")
        result = cut_pattern(p,p.internal_lines[line],sew_along_cut=sew)
        result["patterns"] = [_summary(panel,None)["ref"] for panel in result["patterns"]]
        return result
    return _tool(name,project,"cut along line",apply)


@address.authoring
def offset(name, edges, distance_mm, count=1, project=None):
    """Create offset internal lines from consecutive outline edges at signed distances in mm."""
    from ..operators._2d_offset_copies import offset_copies
    from ..model.pattern_geometry import run_indices
    def apply(p):
        indices = run_indices(len(p.edges),[address.edge_or_refuse(p,e)[1] for e in edges])
        return offset_copies(p,{"source":"outline","edges":[p.edges[i] for i in indices]},
                             distance=distance_mm,count=count)
    return _tool(name,project,"offset outline",apply)


def measure(name, project=None):
    """Return sampled outline area in mm² and perimeter and internal path lengths in mm."""
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree,name)
    return {"area_mm2":float(abs(p.calc_area())), "perimeter_mm":sum(float(e.length) for e in p.edges),
            "internal_mm":[sum(float(e.length) for e in line.edges) for line in p.internal_lines]}


@address.authoring
def merge(name, vertices, project=None):
    """Merge consecutive selected vertex indices to their centre, preserving seam edits."""
    from ..operators import _2d_merge_connected as tool
    from ..model.pattern import boundary_self_intersection
    def apply(p):
        if p.sketch.symmetry_axis != "OFF":
            raise QyapiError("Turn off symmetry before a manual merge")
        selected = {_vertex_index(p, i) for i in vertices}
        elements = [*p.vertices, *(cp for edges, _ in tool.chains_of(p)
                                  for e in edges for cp in e.spline_points)]
        old = [v.impacted for v in elements]
        try:
            for i,v in enumerate(elements):  # Temporary planner flags, no UI selection change.
                v.impacted = i in selected and i < len(p.vertices)
            plan = tool.merge_runs(p)
        finally:
            for v,flag in zip(elements,old):  # Restore the RNA planner flags on refusal too.
                v.impacted = flag
        if not plan["merges"] or boundary_self_intersection(tool.candidate_outline(p, plan))[0]:
            raise QyapiError("Choose connected vertices that leave a valid outline")
        chains = tool.chains_of(p)
        lost = {int(chains[c][0][i].global_uuid) for c,i in plan["edge_removals"]}
        gone = [*lost, *(uid for _,uid in plan["vertex_removals"])]
        tree = p.project
        tool.apply_merges(p,plan)
        tool.refresh_ids(p)
        p.sketch.geometry_written()
        dropped = tree.drop_spans_on_edges(lost)
        p.sketch.rebuild_meshes()
        tree.forget_selected(gone)
        tree.clear_edge_finder()
        return {"removed_edges":sorted(lost), "removed_spans":dropped,
                "retained_vertices":[r["keep_uuid"] for r in plan["merges"]]}
    return _tool(name,project,"merge vertices",apply)


@address.authoring
def rename(name, new_name, project=None):
    """Rename an instance without changing its reference or shared sketch."""
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree,name)
    if not isinstance(new_name,str) or not new_name.strip() or any(
            other != p and other.name == new_name for other in tree.patterns):
        raise QyapiError("A unique pattern name is required", code="NAME_CONFLICT",entity=new_name)
    p.name = new_name
    address.write_done("rename pattern")
    return _summary(p,None)


@address.authoring
def set_granularity(name, granularity_mm, project=None):
    """Set sampling distance in mm, following the current mesh rebuild preference."""
    if not np.isfinite(granularity_mm) or granularity_mm < .5:
        raise QyapiError("Granularity must be at least 0.5 mm")
    def apply(p):
        p.granularity = float(granularity_mm)
        return _summary(p,None)
    return _tool(name,project,"change granularity",apply)


@address.authoring
def set_label(name, edge, label, project=None):
    """Give an outline edge a nonempty unique semantic label."""
    def apply(p):
        e,_ = address.edge_or_refuse(p,edge)
        if not isinstance(label,str) or not label.strip() or any(
                x != e and x.name == label for x in p.edges):
            raise QyapiError("A unique edge label is required", code="NAME_CONFLICT",entity=label)
        e.name = label
        return {"label":label}
    return _tool(name,project,"label edge",apply)


@address.authoring
def create_from_spec(sketch, name=None, fabric=None, granularity_mm=20., project=None):
    """Instantiate a native sketch with named paths in an existing project. Coordinates in mm."""
    return create_many([dict(sketch=sketch, name=name or sketch["id"], fabric=fabric,
                             granularity_mm=granularity_mm)], project)["patterns"][0]


@address.authoring
def create_many(records, project=None):
    """Create independent named sketches as one checked batch. Each record names an existing fabric."""
    from . import garments, sim
    from ..patternlib.garment import UNITS
    tree = address.project_or_refuse(project)
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first", code="RUN_ACTIVE")
    records = [dict(r) for r in records]  # Own input records during preflight.
    staged, fabrics, names = [], {}, set(tree.patterns.keys())
    for record in records:  # Check all definitions and names before allocating any panel.
        sk = record.get("sketch")
        if not isinstance(sk, dict) or not sk.get("id"):
            raise QyapiError("Expected a sketch definition with an ID")
        name = record.get("name") or sk["id"]
        if name in names:
            raise QyapiError("Duplicate pattern name",code="NAME_CONFLICT",entity=name)
        names.add(name)
        fabric = address.fabric_or_refuse(tree,record.get("fabric"))
        fabrics[fabric.name] = fabric
        item = dict(record,id=name,name=name,sketch=sk["id"],fabric=fabric.name)
        garments.validate(dict(format="qianyi.garment", version=1, units=UNITS,
                               sketches=[sk], patterns=[item], fabrics=[{"id":fabric.name}]))
        if "matrix_world" in item:
            raise QyapiError("Use mesh.write for placement or garments.import_spec for full imports")
        staged.append((item, sk))
    if not staged:
        raise QyapiError("Empty pattern batch")
    first = len(tree.patterns)
    try:
        for item,sk in staged:  # Each independent copy gets fresh local identities.
            p = tree.add_pattern()
            p.name = item["name"]
            garments._draw(p,sk)
            garments._set_panel(p,item,fabrics)
            del p.sketch["qy_design_id"]
            del p["qy_design_id"]
            p.generate_mesh(force=True)
            if not p.mesh_object or p.is_invalid:
                raise ValueError(f"Mesh refused on {p.name}")
    except Exception as exc:
        tree.remove_patterns([*tree.patterns[first:]],expand_groups=False)
        address.refresh()
        raise QyapiError(str(exc),code="INVALID_GARMENT") from exc
    sim._discard_payload()
    address.write_done("create panel batch")
    return {"patterns":[_summary(p,None) for p in tree.patterns[first:]]}


def export_spec(name, project=None):
    """Return the resolved panel and its full native sketch, including internal curves."""
    from . import garments
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree,name)
    idx = next(i for i,member in enumerate(tree.patterns) if p==member)
    doc = garments.export_spec(tree.name)["document"]
    panel = doc["patterns"][idx]
    return {"pattern":panel, "sketch":next(s for s in doc["sketches"] if s["id"]==panel["sketch"])}


@address.authoring
def update_spec(name, sketch, project=None):
    """Edit controls and labels in place with identical path topology and IDs. Units are mm."""
    from . import garments
    from ..patternlib.garment import UNITS
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree,name)
    original = export_spec(name,tree.name)["sketch"]
    garments.validate(dict(format="qianyi.garment",version=1,units=UNITS,sketches=[sketch],
                           patterns=[dict(id="p",sketch=original["id"],fabric="f")],fabrics=[dict(id="f")]))
    def layout(sk):
        return [(r["id"],r.get("closed",r["id"]=="outline"),r.get("hole",False),
                 [(e["id"],e["ends"]) for e in r["edges"]])
                for r in [sk["outline"],*sk.get("internal_lines",[])]]  # Ordered path references.
    if layout(original)!=layout(sketch) or sym.enabled(p):
        raise QyapiError("Use topology or symmetry tools for structural edits",code="TOPOLOGY_CHANGE")
    def write(data):
        for (_,_,edges),row in zip(garments.refs._paths(p),[data["outline"],*data.get("internal_lines",[])]):
            for edge,record in zip(edges,row["edges"]):  # Per-owner control write.
                a,b=record["ends"]
                edge.vertex0.co=row["vertices"][a]
                edge.vertex1.co=row["vertices"][b]
                garments._set_curve(edge,record)
        p.sketch.geometry_written()
        p.mark_geometry_changed()
        p.ensure_sections()
    def apply(panel):
        try:
            write(sketch)
            if p.is_invalid or p.calc_area()<=0:
                raise ValueError("Invalid edited geometry")
            p.sketch.rebuild_meshes()
        except Exception:
            write(original)
            p.sketch.rebuild_meshes()
            raise
        return _summary(panel,None)
    return _tool(name,tree.name,"update sketch",apply)


@address.authoring
def set_edge_rest(name, edge, *, path=0, fold_angle_rad=None, shortening=None,
                  whole_line=False, project=None):
    """Set material rest values by edge index, label or reference. Path 0 is the outline.

    Internal paths start at 1. Positive shortening is a fraction, positive folds
    turn toward the material front. Zero clears a field. All sketch readers share the edit.
    """
    from . import refs, _rest
    tree = address.project_or_refuse(project)
    p = address.pattern_or_refuse(tree, name)
    if isinstance(edge, dict):
        refs._project(edge, tree)
        if edge.get("pattern_id") != p.global_uuid:
            raise QyapiError("Wrong edge owner", code="STALE_REFERENCE")
        located = refs.resolve(edge)
        if path and path != located["path"]:
            raise QyapiError("Reference belongs to a different path", code="STALE_REFERENCE")
        path, edge = located["path"], located["index"]
    if type(path) is not int or not 0 <= path <= len(p.internal_lines):
        raise QyapiError("Invalid path index", entity=path)
    if type(whole_line) is not bool or type(edge) not in (int, str):
        raise QyapiError("Expected a boolean whole_line and a valid edge")
    owner = p if not path else p.internal_lines[path - 1]
    e, _ = address.edge_or_refuse(owner, edge)
    targets = _rest.expand_edges([e], whole_line)
    changed = _rest.apply([(item, k, v) for item in targets
                           for k, v in (("fold_angle", fold_angle_rad), ("shortening", shortening))])
    if changed:
        address.write_done("edit material edge settings")
    return {"updated": changed, "patterns": [member.name for member in p.sketch.reading_patterns()],
            "edges": [{"ref": refs._ref(tree, "edge", item, p), "fold_angle_rad": item.fold_angle,
                       "shortening": item.shortening} for item in targets]}
