"""Field-selected snapshots of Qianyi's ordered mesh."""
import numpy as np
from .. import _address as addr, refs
from ..errors import QyapiError
from ...model.pattern_mesh import read_vertex_uv

_FIELDS = ("material_xy", "rest_vertices", "vertices", "matrix_world", "triangles",
           "edges", "boundary_indices", "normals", "uv", "adjacency")


def _status(tree, p):
    obj = p.mesh_object
    return {"name": p.name, "owner": refs._ref(tree, "pattern", p),
            "geometry_revision": refs._revision(p), "mesh_signature": p.mesh_signature,
            "pending": bool(p.mesh_pending or p.is_invalid or obj is None),
            "boundary_ready": p.mesh_edge_point_indices is not None and not p.mesh_pending,
            "reason": p.mesh_error or p.sewing_error or ("pending" if p.mesh_pending else None),
            "vertex_count": len(obj.data.vertices) if obj else 0}


def status(pattern, project=None):
    """Inspect owner, revision, sampling signature and pending state without rebuilding."""
    tree = addr.project_or_refuse(project)
    return _status(tree, addr.pattern_or_refuse(tree, pattern))


def _array(items, prop, width, dtype):
    out = np.empty((len(items), width), dtype=dtype)
    items.foreach_get(prop, out.ravel())
    return out


def _adjacency(edges, n):
    directed = np.vstack((edges, edges[:, ::-1]))
    indices = np.lexsort((directed[:, 1], directed[:, 0]))
    counts = np.bincount(directed[:, 0], minlength=n)
    return {"offsets": np.r_[0, counts.cumsum()].astype(np.int32),
            "indices": directed[indices, 1].copy()}


def _rest_fields(tree, pattern, cache):
    """Compile the connected active graph without generating geometry or binding the engine."""
    from ...model.rest_shape import compile_rest

    if pattern in cache:
        return cache[pattern]
    by_owner = {}
    for s in tree.sewings:  # Only connected participants can affect this snapshot.
        if len(s.sides) == 2 and all(side.pattern is not None and side.pattern.simulation_state != "EXCLUDED"
                                     for side in s.sides):
            by_owner.setdefault(s.pattern1, []).append(s)
            by_owner.setdefault(s.pattern2, []).append(s)
    pending, panels, incident = [pattern], set(), {}
    while pending:  # Visit each owner once, including self-sewn panels.
        current = pending.pop()
        if current in panels:
            continue
        panels.add(current)
        for seam in by_owner.get(current, ()):
            incident[seam.global_uuid] = seam
            pending.append(seam.pattern2 if current == seam.pattern1 else seam.pattern1)
    entries = {}
    for p in panels:  # Each object owns a different topology and material frame.
        if (p.mesh_object is None or p.mesh_pending or p.is_invalid or p.need_geo_update
                or p.mesh_edge_index_map is None):
            raise QyapiError("Grid unavailable", code="MESH_PENDING", entity=p.name,
                             hint="Call data.mesh.rebuild() before inspecting rest settings.")
        obj = p.mesh_object
        mesh = obj.data
        props = obj.qmyi_simulation_props
        entries[p] = dict(edges=_array(mesh.edges, "vertices", 2, np.int32),
                          triangles=_array(mesh.loop_triangles, "vertices", 3, np.int32),
                          vertices=props.get_shape_key_vertices(props.base_key_name),
                          world_matrix=np.asarray(obj.matrix_world))
    try:
        compile_rest(entries, tuple(incident.values()))
    except ValueError as exc:
        raise QyapiError(str(exc), code="INVALID_REST_SHAPE", entity=pattern.name) from exc
    for p, entry in entries.items():  # Retain only the optional results across batch reads.
        cache[p] = {k: entry[k] for k in ("angles", "compress") if k in entry}
    return cache[pattern]


def _read(tree, p, fields, space, rest_cache=None):
    from .. import sim
    row = _status(tree, p)
    row.update(source="scene", unsynced=sim._session.unsynced)
    if row["pending"]:
        raise QyapiError("Mesh not ready", code="MESH_PENDING", entity=p.name,
                         hint="Call data.mesh.rebuild() first.")
    requested = set(_FIELDS if fields is None else [fields] if isinstance(fields, str) else fields)
    allowed = _FIELDS + ("angles", "compress")
    if requested.difference(allowed) or space not in ("LOCAL", "WORLD"):
        raise QyapiError(f"Choose fields from {allowed} and LOCAL or WORLD space")
    obj = p.mesh_object
    props = obj.qmyi_simulation_props
    mesh = obj.data
    matrix = np.array(obj.matrix_world, dtype=np.float64, order="C")
    row.update(space=space, units={"material_xy": "mm", "vertices": "m", "rest_vertices": "m"})
    extra = requested.intersection(("angles", "compress"))
    if extra:
        compiled = _rest_fields(tree, p, {} if rest_cache is None else rest_cache)
        for field in extra:  # Optional arrays use the solver's edge order and sign.
            row[field] = compiled[field].copy() if field in compiled else np.zeros(len(mesh.edges), np.float32)
            row["units"][field] = "rad" if field == "angles" else "relative_length_change"
    if "matrix_world" in requested:
        row["matrix_world"] = matrix
    if "material_xy" in requested or "rest_vertices" in requested:
        rest = props.get_shape_key_vertices(props.base_key_name)
        if rest is None:
            raise QyapiError("Missing material basis", code="MESH_PENDING", entity=p.name)
        if "material_xy" in requested:
            row["material_xy"] = rest[:, :2] * 1000.
        if "rest_vertices" in requested:
            row["rest_vertices"] = rest.copy()
    if "vertices" in requested or "normals" in requested:
        xyz = props.get_simulation_vertices()
        if xyz is None:
            xyz = _array(mesh.vertices, "co", 3, np.float32)
        if "vertices" in requested:
            row["vertices"] = xyz.copy()
    if space == "WORLD":
        for key in ("rest_vertices", "vertices"):  # Two optional position fields.
            if key in row:
                row[key] = np.ascontiguousarray(row[key] @ matrix[:3, :3].T + matrix[:3, 3], np.float32)
    if "uv" in requested:
        uv = read_vertex_uv(mesh)
        row["uv"] = None if uv is None else uv.copy(order="C")
    if "triangles" in requested or "normals" in requested:
        tri = _array(mesh.loop_triangles, "vertices", 3, np.int32)
        if "triangles" in requested:
            row["triangles"] = tri
        if "normals" in requested:
            a, b, c = xyz[tri].transpose(1, 0, 2)
            normal = np.zeros_like(xyz)
            np.add.at(normal, tri.ravel(), np.repeat(np.cross(b-a, c-a), 3, axis=0))
            if space == "WORLD":
                if np.linalg.matrix_rank(matrix[:3, :3]) < 3:
                    raise QyapiError("Singular world matrix", code="INVALID_TRANSFORM", entity=p.name)
                normal = normal @ np.linalg.inv(matrix[:3, :3])
            normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-30)
            row["normals"] = np.ascontiguousarray(normal, dtype=np.float32)
    if "edges" in requested or "adjacency" in requested:
        edges = _array(mesh.edges, "vertices", 2, np.int32)
        if "edges" in requested:
            row["edges"] = edges
        if "adjacency" in requested:
            row["adjacency"] = _adjacency(edges, len(mesh.vertices))
    if "boundary_indices" in requested:
        if p.mesh_edge_point_indices is None:
            raise QyapiError("Boundary walk not ready", code="MESH_PENDING",
                             entity=p.name, hint="Call data.mesh.rebuild() first.")
        row["boundary_indices"] = p.mesh_edge_point_indices[:p.mesh_edge_point_outer_size, 0].astype(np.int32)
    return row


def read(pattern, fields=None, space="LOCAL", project=None):
    """Read owned fields. Explicit angles (rad) and compress (relative change) follow mesh edges."""
    tree = addr.project_or_refuse(project)
    return _read(tree, addr.pattern_or_refuse(tree, pattern), fields, space)


def read_many(patterns=None, fields=None, space="LOCAL", project=None):
    """Read selected panels in request order or all project panels in project order."""
    tree = addr.project_or_refuse(project)
    if isinstance(patterns, (str, dict)):
        patterns = [patterns]
    selected = tree.patterns if patterns is None else [addr.pattern_or_refuse(tree, p)
                                                       for p in patterns]  # Resolve RNA names once.
    cache = {}
    return [_read(tree, p, fields, space, cache) for p in selected]  # Each mesh owns separate RNA buffers.


def rebuild(project=None, *, force=False):
    """Synchronize pending connected grids, optionally forcing every panel. Returns statuses."""
    from .. import sim
    import bpy
    sim._require_synced()
    tree = addr.project_or_refuse(project)
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first", code="RUN_ACTIVE")
    sim._discard_payload()
    try:
        if force:
            tree.rebuild_pending_meshes(force_all=True)
        tree.prepare_pattern_meshes()
        for panel in tree.patterns:  # An unsewn panel may still lack its in-memory boundary.
            if panel.mesh_edge_point_indices is None:
                panel.calc_mesh_edge_points()
    except ValueError as exc:
        raise QyapiError(str(exc), code="MESH_PENDING") from exc
    bpy.context.view_layer.update()
    addr.write_done("synchronize pattern meshes")
    return [_status(tree, p) for p in tree.patterns]  # Per-pattern status.


def scene(fields=None, space="WORLD"):
    """Read active cloth snapshots in simulation order, without preparing a run."""
    from ...simulation.simulation_manager import participation_objects
    addr.refresh()
    panels = (obj.qmyi_simulation_props.pattern for obj in participation_objects()
              if obj.qmyi_simulation_props.is_pattern_mesh)
    cache = {}
    return [_read(p.project, p, fields, space, cache) for p in panels]  # Per-object RNA buffers.


def _number_array(values, shape, kind):
    try:
        result = np.array(values, dtype=np.float64, order="C")
    except (TypeError, ValueError, OverflowError) as exc:
        raise QyapiError(f"Invalid {kind} array") from exc
    if result.shape != shape or not np.isfinite(result).all() or np.any(abs(result) > np.finfo("f").max):
        raise QyapiError(f"Expected finite {kind} array {shape}", code="INVALID_ARRAY", entity=kind)
    return result


def _guard(tree, row):
    p = refs._pattern(tree, row["owner"])
    if p.mesh_pending or p.is_invalid or p.mesh_object is None:
        raise QyapiError("Mesh is pending", code="MESH_PENDING", entity=p.name)
    if not p.mesh_signature or row.get("mesh_signature") != p.mesh_signature:
        raise QyapiError("Stale mesh signature", code="MESH_SIGNATURE_MISMATCH", entity=p.name,
                         hint="Read the current mesh or transfer the attributes explicitly.")
    if p.mesh_object.mode != 'OBJECT':
        raise QyapiError("Leave mesh edit mode before writing", entity=p.name)
    return p


def _plan(tree, row):
    from mathutils import Matrix
    from .constraints import _weights
    if not isinstance(row, dict) or not isinstance(row.get("owner"), dict):
        raise QyapiError("Each update needs an owner reference and mesh_signature")
    p = _guard(tree, row)
    obj = p.mesh_object
    props = obj.qmyi_simulation_props
    count = len(obj.data.vertices)
    matrix = _number_array(row.get("matrix_world", obj.matrix_world), (4, 4), "matrix_world")
    if (not np.allclose(matrix[3], [0, 0, 0, 1]) or
            np.linalg.matrix_rank(matrix[:3, :3]) < 3):
        raise QyapiError("Expected an invertible affine transform", code="INVALID_TRANSFORM", entity=p.name)
    space = row.get("space", "LOCAL")
    if space not in ("LOCAL", "WORLD"):
        raise QyapiError("Choose LOCAL or WORLD")
    old, new = {}, {}
    if "matrix_world" in row:
        if not np.allclose(matrix[:3, :3].T @ matrix[:3, :3],
                           np.diag(np.sum(matrix[:3, :3] ** 2, axis=0)), atol=1e-6):
            raise QyapiError("Blender object placement cannot preserve shear",
                             code="INVALID_TRANSFORM", entity=p.name)
        old["matrix_world"] = obj.matrix_world.copy()
        new["matrix_world"] = Matrix(matrix)
    if "vertices" in row:
        xyz = _number_array(row["vertices"], (count, 3), "vertices")
        if space == "WORLD":
            xyz = (xyz - matrix[:3, 3]) @ np.linalg.inv(matrix[:3, :3]).T
        new["vertices"] = _number_array(xyz, (count, 3), "vertices").astype(np.float32)
        old["vertices"] = props.get_simulation_vertices()
    if "uv" in row:
        old["uv"] = read_vertex_uv(obj.data)
        new["uv"] = _number_array(row["uv"], (count, 2), "uv").astype(np.float32)
    for key, group in (("fixed", props.fix_pin_group_name), ("attached", props.attach_pin_group_name)):
        if key in row:  # Each group has its own RNA storage.
            original = props.get_vertex_group_weight(group)
            old[key] = original if group in obj.vertex_groups else None
            new[key] = _weights(row[key], original)
    if not new or set(row) - {"owner", "mesh_signature", "space", *new}:
        raise QyapiError("Use owner, mesh_signature, space and explicit writable fields only", entity=p.name)
    return obj, old, new


def _apply(obj, values):
    from ...model.pattern_mesh import write_vertex_uv, UV_LAYER_NAME
    props = obj.qmyi_simulation_props
    if "matrix_world" in values:
        obj.matrix_world = values["matrix_world"]
    if "vertices" in values:
        if values["vertices"] is None:
            props.remove_shape_key(props.simulation_key_name)
        else:
            props.set_simulation_vertices(values["vertices"])
    if "uv" in values:
        if values["uv"] is None:
            layer = obj.data.uv_layers.get(UV_LAYER_NAME)
            if layer:
                obj.data.uv_layers.remove(layer)
        else:
            write_vertex_uv(obj.data, values["uv"])
    for key, group in (("fixed", props.fix_pin_group_name), ("attached", props.attach_pin_group_name)):
        if key in values:  # RNA group writes are separate operations.
            if values[key] is not None:
                props.set_vertex_group_weight(group, values[key])
            elif group in obj.vertex_groups:
                obj.vertex_groups.remove(obj.vertex_groups[group])
                if props.weight_cache is not None:
                    props.weight_cache.pop(group, None)
    obj.data.update()


def write_many(updates, project=None):
    """Write checked rows atomically. LOCAL/WORLD vertices in m, UV, matrix, fixed or attached."""
    from .. import sim
    sim._require_synced()
    import bpy
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first", code="RUN_ACTIVE")
    tree = addr.project_or_refuse(project)
    plans = [_plan(tree, row) for row in updates]  # Preflight all RNA owners before writing.
    if not plans or len({obj for obj, _, _ in plans}) != len(plans):
        raise QyapiError("Provide a nonempty batch with unique owners")
    applied = []
    try:
        for obj, old, new in plans:  # Each RNA mesh owns separate shape keys.
            applied.append((obj, old))
            _apply(obj, new)
        bpy.context.view_layer.update()
        for obj, _, new in plans:  # Parents and constraints can change the resulting matrix.
            if "matrix_world" in new and not np.allclose(obj.matrix_world, new["matrix_world"],
                                                         rtol=1e-6, atol=1e-6):
                raise ValueError(f"{obj.name}: world transform changed during evaluation")
    except Exception as error:
        failed = []
        for obj, old in reversed(applied):  # Restore in reverse write order.
            try:
                _apply(obj, old)
            except Exception:
                failed.append(obj.name)
        bpy.context.view_layer.update()
        if failed:
            sim._discard_payload()
        raise QyapiError(str(error), code="WRITE_FAILED", affected=failed) from error
    if any(set(new) - {"uv"} for _, _, new in plans):
        sim._discard_payload()
    addr.write_done("write panel attributes")
    return {"updated": [o.name for o, _, _ in plans]}


def write(snapshot, **fields):
    """Write explicit fields against one snapshot's owner and signature. Positions use its space."""
    return write_many([dict(fields, owner=snapshot["owner"], mesh_signature=snapshot["mesh_signature"],
                            space=fields.get("space", snapshot["space"]))],
                      project=refs.resolve(snapshot["owner"])["project"])


def set_vertices_many(updates, project=None):
    """Write a batch of signed owner rows with LOCAL or WORLD positions in metres."""
    return write_many(updates, project=project)
