"""Native editable design exchange. Only the caller's explicit document is read."""
from __future__ import annotations
import json

import bpy
import numpy as np
from mathutils import Matrix

from ..patternlib.garment import GarmentSpec, GarmentError, UNITS
from ..model.qianyi_project import create_project_tree, get_unique_name
from . import _address as addr, refs, sim, projects
from .errors import QyapiError

_FABRIC = ("weight", "thickness", "friction", "stretch", "bending", "color",
           "physical", "membrane_n_m", "flexural_unm")
_FIELDS = {"mirror":"is_mirror", "anchor_mm":"anchor", "rotation_rad":"rotation",
           "grain_dir_rad":"grain_dir", "granularity_mm":"granularity",
           "pressure_pa":"pressure", "collision_layer":"collision_layer",
           "simulation_state":"simulation_state", "stiffness_scale":"stiffness_scale"}


def _spec(value):
    try:
        return GarmentSpec.from_dict(value.to_dict() if isinstance(value, GarmentSpec) else value)
    except GarmentError as exc:
        raise QyapiError(str(exc), code="INVALID_GARMENT", entity=exc.path,
                         hint="Check the v1 field at the reported path.") from exc


def validate(document):
    """Check a v1 design without mutation. Reports remaining live engine checks."""
    return _spec(document).validate()


def _tag(obj, record):
    obj["qy_design_id"] = record["id"]
    if "source" in record:
        obj["qy_source"] = json.dumps(record["source"], ensure_ascii=False)


def _identity(obj, prefix):
    out = {"id": obj.get("qy_design_id", f"{prefix}{obj.global_uuid}")}
    if "qy_source" in obj:
        out["source"] = json.loads(obj["qy_source"])
    return out


def _set_curve(edge, record):
    kind = record.get("kind", "straight")
    handles = record.get("handles", [None, None])
    modes = record.get("types", [None, None])
    edge.set_curve(kind, handles[0], handles[1], record.get("points"), modes[0], modes[1])
    edge.name = record.get("label", "")
    edge.fold_angle = record.get("fold_angle_rad", 0.)
    edge.shortening = record.get("shortening", 0.)
    edge["qy_sewable"] = record.get("sewable", True)
    _tag(edge, record)


def _draw(p, sk):
    outline = sk["outline"]
    _tag(p.sketch, sk)
    if "source" in outline:
        p.sketch["qy_outline_source"] = json.dumps(outline["source"])
    for point in outline["vertices"]:  # Allocate every vertex before edge references.
        p.add_vertex(point)
    for record in outline["edges"]:  # Each edge owns RNA controls.
        _set_curve(p.add_edge(*record["ends"], update=False), record)
    for line in sk.get("internal_lines", []):  # Internal paths use sketch-local vertex indices.
        xy = line["vertices"]
        segments = [{"p0":xy[a], "p1":xy[b], "h1":(0,0), "h2":(0,0)}
                    for a,b in (e["ends"] for e in line["edges"])]
        target = p.add_internal_line(segments, is_loop=line.get("closed", False))
        target.is_hole = line.get("hole", False)
        _tag(target, line)
        for edge, record in zip(target.edges, line["edges"]):  # Preserve native spline controls.
            _set_curve(edge, record)
    p.sketch.symmetry_axis = sk.get("symmetry_axis","OFF")
    p.sketch.symmetry_offset = sk.get("symmetry_offset_mm",0)
    p.mark_geometry_changed()


def _set_panel(p, record, fabrics):
    _tag(p, record)
    p.fabric = fabrics[record["fabric"]]
    for field, prop in _FIELDS.items():  # Each RNA property has distinct constraints.
        if field in record:
            setattr(p, prop, record[field])
    p.mark_geometry_changed()
    p.ensure_sections()
    if p.is_invalid or p.calc_area() <= 0:
        raise ValueError(f"Invalid outline {record['id']}")


def _edge_map(p):
    return {("outline" if kind == "outline" else _identity(path, "l")["id"]):
            {_identity(e,"e")["id"]: e for e in edges}
            for kind,path,edges in refs._paths(p)}  # Each edge belongs to an independent RNA path.


def _runs(p, side):
    edges = _edge_map(p)
    runs = []
    for i, span in enumerate(side["spans"]):  # Ordered variable-length RNA spans.
        try:
            chain = edges[span["path"]]
            a, b = span["start"], span["end"]
            first, last = chain[a[0]], chain[b[0]]
            if not first.get("qy_sewable", True) or not last.get("qy_sewable", True):
                raise QyapiError("Edge is marked unsewable", code="INVALID_SEAM", entity=i)
            runs.append((first, a[1], last, b[1], span.get("reverse", False)))
        except (KeyError, IndexError, TypeError) as exc:
            raise QyapiError(f"Unknown edge in {p.name} span {i}", entity=i, code="INVALID_SEAM") from exc
    return runs


def _add_seams(tree, rows, panels):
    start = len(tree.sewings)
    for record in rows:  # Append without repeated global linking.
        a, b = record["a"], record["b"]
        p, q = panels[a["pattern"]], panels[b["pattern"]]
        seam = tree.add_sewing_spans(_runs(p,a), _runs(q,b), pattern1=p, pattern2=q,
                                     color=record.get("color"), update=False)
        if seam is None:
            raise QyapiError(tree.last_sewing_error or "Seam refused",
                             code="INVALID_SEAM", entity=record["id"])
        seam.get_temp_data()
        seam.side1.get_temp_data()
        seam.side2.get_temp_data()
        seam.fold_angle = record.get("fold_angle_rad", 0.)
        seam.side1.shortening = a.get("shortening", 0.)
        seam.side2.shortening = b.get("shortening", 0.)
        _tag(seam, record)
    addr.refresh()
    if rows:
        try:
            tree.calc_all_sewings_sections()
            for i in range(start, len(tree.sewings)):  # Resolve wrappers after all appends.
                tree.sewings[i].update()
        except Exception as exc:
            raise QyapiError(str(exc), code="INVALID_SEAM",
                             entity=[r["id"] for r in rows]) from exc


def _name(collection, record, rename, report):
    wanted = record.get("name", record["id"])
    actual = get_unique_name(collection, wanted)
    if wanted != actual:
        if not rename:
            raise QyapiError(f"Name conflict: {wanted}", code="NAME_CONFLICT", entity=record["id"])
        report.append({"id":record["id"],"from":wanted,"to":actual})
    return actual


def _populate(tree, doc, rename, report):
    tree["qy_provenance"] = json.dumps(doc.get("provenance", {}), ensure_ascii=False)
    if "source" in doc:
        tree["qy_source"] = json.dumps(doc["source"])
    for i, fabric in enumerate(doc["fabrics"]):  # Reuse the newly allocated default slot.
        target = tree.get_default_fabric() if not i else tree.fabrics.add()
        target.get_temp_data()
        target.name = _name([f.name for f in tree.fabrics[:-1]], fabric, rename, report)
        _tag(target, fabric)
        for key in _FABRIC:  # The schema maps fields directly to RNA properties.
            if key in fabric:
                setattr(target, key, fabric[key])
    tree.refresh_collection_uuid(tree.fabrics)
    fabrics = {_identity(f,"f")["id"]: f for f in tree.fabrics}
    sketches = {sk["id"]:sk for sk in doc["sketches"]}
    owners = {}
    for record in doc["patterns"]:  # A shared sketch is instantiated only once.
        sid = record["sketch"]
        name = _name(tree.patterns, record, rename, report)
        p = tree.add_pattern(sketch=tree.sketches[owners[sid]] if sid in owners else None)
        p.name = name
        if sid not in owners:
            owners[sid] = len(tree.sketches)-1
            _draw(p, sketches[sid])
        _set_panel(p, record, fabrics)
    if len(owners) != len(sketches):
        raise QyapiError("Unreferenced sketches", code="INVALID_GARMENT",
                         entity=sorted(set(sketches)-set(owners)))
    addr.refresh()
    panels = {_identity(p, "p")["id"]:p for p in tree.patterns}
    _add_seams(tree, doc.get("sewings", []), panels)
    tree.rebuild_pending_meshes(force_all=True)
    tree.prepare_pattern_meshes()
    for record in doc["patterns"]:  # Effective matrices already include reflection.
        if "matrix_world" in record:
            panels[record["id"]].mesh_object.matrix_world = Matrix(record["matrix_world"])
    bpy.context.view_layer.update()
    for record in doc["patterns"]:  # Blender can discard shear during matrix decomposition.
        if "matrix_world" in record and not np.allclose(panels[record["id"]].mesh_object.matrix_world,
                                                        record["matrix_world"], atol=1e-6, rtol=1e-6):
            raise QyapiError("Placement cannot be represented", code="INVALID_TRANSFORM", entity=record["id"])
    for seam in tree.sewings:  # Every declared seam must actually produce stitches.
        if not seam.get_stitch_data()["stitches"].size:
            raise QyapiError("Empty stitch grid", entity=_identity(seam,"s")["id"], code="INVALID_SEAM")
    return {key:{_identity(item, "")["id"]:refs._ref(tree, kind, item) for item in coll}
            for key,kind,coll in (("patterns","pattern",tree.patterns),("sketches","sketch",tree.sketches),
                                  ("sewings","seam",tree.sewings),("fabrics","fabric",tree.fabrics))}


def import_spec(document, *, name=None, rename=False, activate=True):
    """Stage and validate a new editable project. No untrusted code or sidecar loading."""
    sim._require_synced()
    spec = _spec(document)
    doc = spec.to_dict()
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run before importing", code="RUN_ACTIVE")
    requested = name or doc.get("name","Garment")
    if not rename and requested in bpy.data.node_groups:
        raise QyapiError("Project name conflict", code="NAME_CONFLICT", entity=requested)
    display_names = [p.name for p in addr.get_all_node_tree()]
    if not rename and requested in display_names:
        raise QyapiError("Project name conflict", code="NAME_CONFLICT", entity=requested)
    previous = addr.active_project()
    old_index = bpy.context.scene.qmyi.active_project_index
    old_meshes = set(bpy.data.meshes)
    tree = create_project_tree(get_unique_name(display_names, requested))
    conversions = []
    try:
        if tree.name != requested:
            conversions.append({"from":requested, "to":tree.name})
        mapping = _populate(tree, doc, rename, conversions)
        if activate:
            projects._set_active(tree)
        elif previous is not None:
            projects._set_active(previous)
    except Exception as error:
        try:
            tree.remove_patterns(list(tree.patterns), expand_groups=False)
        finally:
            bpy.data.node_groups.remove(tree)
            for mesh in set(bpy.data.meshes)-old_meshes:  # Staged IDs without a surviving owner.
                if not mesh.users:
                    bpy.data.meshes.remove(mesh)
            bpy.context.scene.qmyi.active_project_index = old_index
            addr.refresh()
        if isinstance(error, QyapiError):
            raise
        raise QyapiError(str(error), code="IMPORT_FAILED", entity=requested) from error
    sim._discard_payload()
    addr.write_done("import garment")
    return {"project":tree.name, "requested":spec.validate()["counts"],
            "accepted":{key:len(rows) for key,rows in mapping.items()}, "id_map":mapping,
            "conversions":conversions, "omissions":["generator_links"] if doc.get("provenance") else [],
            "errors":[]}


def load(path, **options):
    """Read only the explicitly selected native JSON file and stage its design."""
    try:
        spec = GarmentSpec.load(path)
    except (ValueError, OSError) as exc:
        raise QyapiError(str(exc), code="INVALID_GARMENT", entity=getattr(exc,"path",str(path))) from exc
    return import_spec(spec, **options)


def _encode_path(kind, path, edges, index):
    outline = kind == "outline"
    record = {"id":"outline"} if outline else _identity(path,"l")
    if outline and "qy_outline_source" in path:
        record["source"] = json.loads(path["qy_outline_source"])
    closed = outline or path.is_loop
    xy = [list(e.vertex0.co) for e in edges]  # Path-local indices, independent of sketch order.
    if not closed:
        xy.append(list(edges[-1].vertex1.co))
    encoded = []
    for i, e in enumerate(edges):  # Each curve can have a distinct set of controls.
        item = _identity(e,"e")
        if e.fold_angle:
            item["fold_angle_rad"] = e.fold_angle
        if e.shortening:
            item["shortening"] = e.shortening
        item.update(ends=[i,(i+1) % len(xy)], kind=e.kind, label=e.name,
                    sewable=bool(e.get("qy_sewable",True)))
        if e.kind != "straight":
            item.update(handles=[list(e.handle1.co),list(e.handle2.co)],
                        types=[e.handle1_type,e.handle2_type])
        if e.kind == "spline":
            item["points"] = [list(pt.co) for pt in e.spline_points]
        index[e.global_uuid] = (record["id"],item["id"])
        encoded.append(item)
    return dict(record, closed=closed, hole=not outline and path.is_hole, vertices=xy, edges=encoded)


def _encode_side(side, index):
    spans = []
    for run in side.spans:  # Preserve authored order rather than reconstructing it from samples.
        path, a = index[run.line1_uuid]
        other, b = index[run.line2_uuid]
        if path != other:
            raise QyapiError("Span crosses paths", code="INVALID_SEAM")
        spans.append(dict(path=path, start=[a,float(run.pos1)], end=[b,float(run.pos2)],
                          reverse=run.reverse))
    row = {"pattern":_identity(side.pattern,"p")["id"], "spans":spans}
    if side.shortening:
        row["shortening"] = side.shortening
    return row


def export_spec(project=None):
    """Return a resolved v1 document plus loss report. No sampling or solver update."""
    tree = addr.project_or_refuse(project)
    doc = dict(format="qianyi.garment", version=1, units=dict(UNITS), name=tree.name,
               fabrics=[], sketches=[], patterns=[], sewings=[])
    if "qy_source" in tree:
        doc["source"] = json.loads(tree["qy_source"])
    if "qy_provenance" in tree and json.loads(tree["qy_provenance"]):
        doc["provenance"] = json.loads(tree["qy_provenance"])
    if len(tree.generators):
        from . import generators
        doc["provenance"] = generators.list(project=tree.name)
    fabrics = {}
    for f in tree.fabrics:  # One RNA fabric per record.
        row = _identity(f,"f")
        fabrics[f.global_uuid] = row["id"]
        row.update(name=f.name, weight=f.weight, thickness=f.thickness, friction=f.friction,
                   stretch=list(f.stretch), bending=list(f.bending), color=list(f.color))
        if f.physical or f.is_property_set("membrane_n_m") or f.is_property_set("flexural_unm"):
            row.update(physical=f.physical, membrane_n_m=list(f.membrane_n_m),
                       flexural_unm=list(f.flexural_unm))
        doc["fabrics"].append(row)
    index, seen = {}, set()
    for p in tree.patterns:  # Each instance owns its own placement.
        sketch = p.sketch
        sk = _identity(sketch,"k")
        if sketch.global_uuid not in seen:
            paths = [_encode_path(kind,line,edges,index) for kind,line,edges in refs._paths(p)]
            sk.update(outline=paths[0], internal_lines=paths[1:], symmetry_axis=sketch.symmetry_axis,
                      symmetry_offset_mm=sketch.symmetry_offset)
            doc["sketches"].append(sk)
            seen.add(sketch.global_uuid)
        row = _identity(p,"p")
        row.update(name=p.name, sketch=sk["id"], fabric=fabrics.get(p.fabric_uuid, doc["fabrics"][0]["id"]))
        for key, prop in _FIELDS.items():  # Per-property RNA reads.
            row[key] = list(p.anchor) if key == "anchor_mm" else getattr(p, prop)
        if p.mesh_object:
            row["matrix_world"] = np.array(p.mesh_object.matrix_world).tolist()
        doc["patterns"].append(row)
    for sw in tree.sewings:  # Ordered, directed side records.
        row = _identity(sw,"s")
        if sw.fold_angle:
            row["fold_angle_rad"] = sw.fold_angle
        row.update(a=_encode_side(sw.side1,index), b=_encode_side(sw.side2,index), color=list(sw.color))
        doc["sewings"].append(row)
    omissions = ["sampled_mesh","uv","pins","draped_pose","animation","solver_history","colliders"]
    if "provenance" in doc:
        omissions.append("generator_links")
    return {"document":_spec(doc).to_dict(), "omissions":omissions, "errors":[]}


def save(path, project=None):
    """Write native JSON to the supplied path. Return omissions without duplicating the design."""
    report = export_spec(project)
    spec = _spec(report.pop("document"))
    try:
        spec.save(path)
    except OSError as error:
        raise QyapiError(str(error), code="WRITE_FAILED", entity=str(path)) from error
    return dict(report, path=str(path), counts=spec.validate()["counts"])
