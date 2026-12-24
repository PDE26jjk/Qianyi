"""Managed component generation: pure plans, staged sketches and one publication."""
import json

import bpy
import numpy as np

from . import generators as legacy, global_data, project_library as library
from .model.generator import refresh_generators
from .model.model_data import register_parent, refresh_all_uuids
from .patternlib import component
from .patternlib.land import land_pattern, landed_boundary
from .qyapi import _address as addr, sim
from .qyapi.errors import QyapiError


def ready():
    sim._require_idle()


def slots(tree, gen):
    live = {p.global_uuid: p for p in tree.patterns}
    return {o.slot: live[o.pattern_uuid] for o in gen.outputs}


def sides(seam):
    return [(side.pattern_uuid, [(r.line1_uuid, r.pos1, r.line2_uuid, r.pos2, r.reverse)
                                 for r in side.spans]) for side in seam.sides]


def _edge_state(edge, legacy=None, internal=False):
    # Blender can materialize both VECTOR handles on the first draw or undo.
    # Those placeholder coordinates have no effect on the authored curve.
    if legacy:
        handles = [tuple(h.co) for h in edge.handles]
        if internal and edge.kind == "straight" and legacy != "raw":
            handles = [] if legacy == "cold" else [(0., 0.), (0., 0.)]
    else:
        handles = [(mode, tuple(edge.handles[i].co) if mode != "VECTOR" and i < len(edge.handles) else None)
                   for i, mode in enumerate((edge.handle1_type, edge.handle2_type))]
    return (edge.name, tuple(edge.vertex_index), edge.kind, edge.fold_angle, edge.shortening,
            handles, [tuple(v.co) for v in edge.spline_points])


def signature(tree, gen, retired=(), keep=None, *, legacy=None):
    geometry = []
    for slot, p in slots(tree, gen).items():  # Separate RNA sketch for each output.
        if keep is not None and slot not in keep:
            continue
        paths = [(line.name, len(line.edges)) if legacy else
                 (line.name, len(line.edges), line.is_loop, line.is_hole) for line in p.internal_lines]
        edges = [_edge_state(e, legacy) for e in p.edges]
        edges.extend(_edge_state(e, legacy, internal=True) for line in p.internal_lines for e in line.edges)
        geometry.append((slot, p.global_uuid, [tuple(v.co) for v in p.vertices], paths, edges))
    seams = [(s.generated_key, sides(s)) for i, s in enumerate(tree.sewings)
             if i not in retired and s.generated_by == gen.global_uuid]
    return ("" if legacy else "v2:") + library.digest([geometry, seams])


def unchanged(tree, gen):
    expected = gen.managed_digest
    if expected.startswith("v2:"):
        return signature(tree, gen) == expected
    # Old builds stored either the uninitialized or the drawn straight crease handles.
    # Only migrate on successful publication. Never accept an arbitrary first snapshot.
    return any(signature(tree, gen, legacy=state) == expected for state in ("raw", "cold", "drawn"))


def references(panel):
    edges = {("outline", e.name): e for e in panel.edges}
    for path in panel.internal_lines:  # Each path has its own local edge order.
        edges.update({(path.name, i): e for i, e in enumerate(path.edges)})
    return edges


def validate(spec, current):
    for p in spec.patterns:  # Validate each material domain before writing RNA.
        step = current[p.name].granularity if p.name in current else (p.spacing or 20.)
        if p.spacing and step > p.spacing + 1e-5:
            raise ValueError(f"{p.name}: use mesh spacing <= {p.spacing:g} mm")
        landed = land_pattern(p)
        points = np.asarray([landed.vertices[e.v0] for e in landed.edges])
        if len(points) < 3 or not np.isfinite(points).all():
            raise ValueError(f"{p.name}: invalid boundary")
        if any(e.kind != "straight" for e in landed.edges):
            from .model.pattern import boundary_self_intersection
            if addr.degenerate_pair(points, step) is not None:
                raise ValueError(f"{p.name}: coincident boundary vertices")
            points = landed_boundary(landed)
            if boundary_self_intersection(points)[0]:
                raise ValueError(f"{p.name}: intersecting curves")
        else:
            addr.check_outline(points, step, p.name)
        if p.folds:
            xy = np.concatenate([np.asarray(f.points) for f in p.folds])
            # Even-odd containment, accepting boundary endpoints.
            a, b = points, np.roll(points, -1, axis=0)
            d = b-a
            r = xy[:, None, :] - a
            t = np.clip((r*d).sum(axis=2)/(d*d).sum(axis=1), 0., 1.)
            boundary = np.any(np.linalg.norm(r-t[..., None]*d, axis=2) < 1e-5, axis=1)
            cross = d[:, 0]*r[..., 1] - d[:, 1]*r[..., 0]
            cuts = ((r[..., 1] < 0) != (xy[:, None, 1] < b[:, 1])) & ((cross > 0) == (d[:, 1] > 0))
            if not np.all(boundary | np.logical_xor.reduce(cuts, axis=1)):
                raise ValueError(f"{p.name}: fold outside panel")


def prepare(tree, key, *, single=None, values=None, create=False, migrate=None):
    if ":" in key:
        module, record = library.load(tree, key, disk=single is None and not create)
    else:
        from .patternlib import registry
        module = registry.get(key)
        info = registry.info(key)
        if info.source != "builtin" or not getattr(module, "MANAGED_SEAMS", False) or not (create or single):
            raise QyapiError("Use global reload for installed components")
        record = dict(revision=f"builtin:{info.version}", schema=info.params, version=info.version,
                      bundle={"entry": {"label": info.label}})
    saved = json.loads(tree.applied_sources).get(key, {})
    schema = record["schema"]
    groups = [single] if single else [g for g in tree.generators if g.component_id == key]
    if create:
        groups = [None]
    plans, reports, targets = [], [], {}
    for gen in groups:  # Every linked instance uses its own parameter map.
        name = gen.name if gen else key
        try:
            old = slots(tree, gen) if gen else {}
            if gen and not unchanged(tree, gen):
                raise ValueError("Owned geometry or seams were edited. Detach before replacing edits")
            inputs = dict(values or {})
            if gen and single is None:
                for k, value in gen.values().items():  # Match named schema entries.
                    dest = (migrate or {}).get(k, k)
                    if dest is None:
                        continue
                    src, dst = saved["schema"][k], schema.get(dest)
                    if dst is None or any(src.get(f) != dst.get(f) for f in ("type", "unit")):
                        raise ValueError(f"Parameter {k} needs explicit migration")
                    if dest in inputs:
                        raise ValueError(f"Duplicate migration: {dest}")
                    inputs[dest] = value
                if component.clamp_values(schema, inputs) != inputs:
                    raise ValueError("Resolve values outside the new range before reload")
            spec = component.build_project(key, module, inputs)
            validate(spec, old)
            report = dict(generator=name, params=spec.params, slots=[p.name for p in spec.patterns],
                          folds=sum(len(p.folds) for p in spec.patterns),
                          seams=[s.key for s in spec.seams], remaps=[], pending_meshes=[],
                          requires_prepare=True)
            for panel in spec.patterns:  # Resolve external references by semantic labels.
                if panel.name not in old:
                    continue
                names = {("outline", e.name) for e in land_pattern(panel).edges}
                names.update((f.key, i) for f in panel.folds for i in range(len(f.points)-1))
                for member in old[panel.name].sketch_members():
                    targets[member.global_uuid] = (gen.global_uuid, report, names, {
                        e.global_uuid: label for label, e in references(member).items()})
            removed = sorted(set(old)-set(report["slots"]))
            report["removed"] = removed
            for slot in removed:  # Never delete handmade attachments or instance chains.
                p = old[slot]
                if len(p.sketch_members()) > 1:
                    raise ValueError(f"Detach copies before removing {slot}")
                targets[p.global_uuid] = (gen.global_uuid, report, set(), {})
            plans.append((gen, spec))
            reports.append(report)
        except Exception as exc:
            raise QyapiError(f"{name}: {exc}") from exc
    attachments = []
    for i, seam in enumerate(tree.sewings):  # Both endpoints must survive together.
        for pid, runs in sides(seam):
            if pid not in targets:
                continue
            owner, report, names, labels = targets[pid]
            attachments.append((i, seam.global_uuid, sides(seam)))
            if seam.generated_by == owner:
                continue
            for start, _, end, _, _ in runs:
                for uid in (start, end):
                    if labels.get(uid) not in names:
                        raise QyapiError(f"{report['generator']}: external seam {i} loses {labels.get(uid)}")
            report["remaps"].append(i)
    token = library.digest([tree.session_uid, key, saved.get("revision"), record["revision"],
                            reports, [(g.global_uuid, g.managed_digest, g.values()) for g in groups if g],
                            sorted(targets), attachments])
    return plans, record, dict(project=tree.name, component=key, previous=saved.get("revision"),
                               revision=record["revision"], instances=reports, token=token)


def transfer_ids(old, new):
    """Swap compatible semantic IDs. Repeating the swap restores the previous graph."""
    left, right = references(old), references(new)
    left.update({("path", line.name): line for line in old.internal_lines})
    right.update({("path", line.name): line for line in new.internal_lines})
    for key in left.keys() & right.keys():  # UUIDs belong to individual RNA entries.
        a, b = left[key], right[key]
        adata, bdata = a.get_temp_data(), b.get_temp_data()
        a.global_uuid, b.global_uuid = b.global_uuid, a.global_uuid
        adata["uuid"], bdata["uuid"] = a.global_uuid, b.global_uuid
        global_data.uuid2obj[a.global_uuid] = a
        global_data.uuid2obj[b.global_uuid] = b


def sketch_for(tree, panel):
    sketch = tree.add_sketch()
    landed = land_pattern(panel)
    for xy in landed.vertices:  # One RNA vertex per boundary point.
        sketch.own(sketch.vertices.add()).co = xy
    for e in landed.edges:  # Each landed edge owns Blender handles.
        edge = sketch.own(sketch.edges.add())
        register_parent(edge, sketch)
        edge.vertex_index = e.v0, e.v1
        edge.name = e.name
        if e.kind == "bezier":
            edge.set_curve(e.kind, e.points[1], e.points[2])
        else:
            edge.handle1.co = edge.handle2.co = (0., 0.)
        edge.need_update_points = True
    for path in panel.folds:  # Bulk initialization avoids a full sketch update per crease.
        line = sketch.own(sketch.internal_lines.add())
        line.name = path.key
        offset = len(sketch.vertices)
        for xy in path.points:
            sketch.own(sketch.vertices.add()).co = xy
        for i in range(offset, len(sketch.vertices)-1):
            edge = line.add_edge(i, i+1, update=False)
            edge.fold_angle = path.angle
    sketch.refresh_collection_uuid(sketch.internal_lines)
    return sketch


def put_sides(seam, entries):
    for side, (pid, spans) in zip((seam.side1, seam.side2), entries):  # Reuse both side identities.
        side.get_temp_data()
        side.sewing = seam
        side.pattern_uuid = pid
        side.spans.clear()
        for a, u, b, v, rev in spans:  # One RNA record per directed run.
            r = side.spans.add()
            r.line1_uuid, r.pos1, r.line2_uuid, r.pos2, r.reverse = a, u, b, v, rev
    seam.need_render_update = True


def generated_sides(panels, seam, expanded):
    result = []
    for slot, runs in ((seam.pattern_a, seam.a), (seam.pattern_b, seam.b)):  # Each named side.
        p = panels[slot]
        edges = {e.name: e.global_uuid for e in p.edges}
        entries = []
        for r in runs:  # Source arcs and polylines may expand to multiple consecutive editor edges.
            first, last = expanded[slot][r.edge]
            rev = r.start > r.end
            if first != last and {r.start, r.end} != {0., 1.}:
                raise ValueError(f"Use explicit pieces for a partial span on split curve {slot}.{r.edge}")
            if rev:
                first, last = last, first
            entries.append((edges[first], r.start, edges[last], r.end, rev))
        result.append((p.global_uuid, entries))
    return result


def parameters(gen, record, values):
    gen.suppress_rebuild = True
    try:
        gen.version = record["version"]
        # A slider callback must not destroy its own RNA property.
        if gen.id_data.applied_sources and (not gen.params or
                json.loads(gen.id_data.applied_sources).get(gen.component_id, {}).get("schema") != record["schema"] or
                [p.key for p in gen.params] != list(record["schema"])):
            gen.params.clear()
            gen._apply_schema({"params": record["schema"]})
        gen.set_values(values)
        gen.applied_values = json.dumps(gen.values())
    finally:
        gen.suppress_rebuild = False


def erase_seam(tree, i):
    seam = tree.sewings[i]
    tree.forget_selected({seam.global_uuid, *(s.global_uuid for s in seam.sides)})
    seam.forget_identity()
    tree.sewings.remove(i)


def mesh_state(p):
    points = np.empty(len(p.geo_points)*2, dtype=np.float32)
    if len(points):
        p.geo_points.foreach_get("co", points)
    return dict(mesh_signature=p.mesh_signature, pending_offset=tuple(p.pending_offset),
                pending_scale=p.pending_scale, pending_basis_angle=p.pending_basis_angle,
                mesh_triangles=p.mesh_triangles, need_geo_update=p.need_geo_update,
                meshed_grid=p.meshed_grid, mesh_pending=p.mesh_pending, mesh_error=p.mesh_error,
                need_sewing_update=p.need_sewing_update, validity_state=p.validity_state), points


def restore_mesh_state(p, state):
    fields, points = state
    if not fields["mesh_pending"] and p.mesh_object:
        p.calc_mesh_edge_points()
    for key, value in fields.items():  # Restore typed RNA and session-only values.
        setattr(p, key, value)
    p.geo_points.clear()
    for xy in points.reshape(-1, 2):  # One saved boundary point per RNA entry.
        p.geo_points.add().co = xy
    if p.mesh_renderer and p.mesh_object:
        p.mesh_renderer.create_batch(p.mesh_object)


def publish(tree, plans, record, result, name=None):
    ready()
    key = result["component"]
    saved = json.loads(tree.applied_sources)
    previous = saved.get(key)
    old_count = len(tree.sewings)
    gen_count, panel_count = len(tree.generators), len(tree.patterns)
    rest = tree.rest_revision
    original = [(s.global_uuid, sides(s)) for s in tree.sewings]
    backup, meshes, old_params, affected, flags, swaps = {}, {}, {}, set(), {}, []
    active = tree.active_generator_index
    old_outputs = {g.global_uuid: len(g.outputs) for g, _ in plans if g}
    removed = []
    current = key
    try:
        for i, (gen, spec) in enumerate(plans):  # Write new sketches without destroying the old data.
            if gen is None:
                gen = tree.generators.add()
                gen.component_id = key
                gen.name = legacy._unique_name(tree, name or record["bundle"]["entry"].get("label", key))
                refresh_generators(tree)
                plans[i] = gen, spec
                tree.active_generator_index = gen_count
            else:
                old_params[gen.global_uuid] = gen.applied_values, gen.managed_digest
            current = gen.name
            removed.extend(o.pattern_uuid for o in gen.outputs if o.slot in result["instances"][i]["removed"])
            result["instances"][i]["generator"] = current
            for panel in spec.patterns:  # Pattern and instance identities stay in place.
                sk = sketch_for(tree, panel)
                if not gen.output_for(panel.name):
                    pname = addr.unique_name(tree, panel.name)
                    p = tree.add_pattern(sk)
                    p.name, p.generator_uuid = pname, gen.global_uuid
                    gen.set_output(panel.name, p.global_uuid)
                    p.granularity = panel.spacing or 20.
                    affected.add(p.global_uuid)
                else:
                    p = slots(tree, gen)[panel.name]
                    old = p.sketch
                    transfer_ids(old, sk)
                    swaps.append((old.global_uuid, sk.global_uuid))
                    members = p.sketch_members()
                    sk.owner = p
                    for member in members:
                        uid = member.global_uuid
                        backup[uid] = member.sketch_uuid
                        member.sketch = sk
                        affected.add(uid)
                sk.initialize()
                sk.update()
        refresh_all_uuids()
        panels = {p.global_uuid: p for p in tree.patterns}
        connected = set(affected)
        for uid in affected:  # Capture pending flags before the first invalidation.
            connected.update(p.global_uuid for p in panels[uid].get_connected_patterns_and_sewings()[0])
        connected.difference_update(removed)
        flags = {uid: mesh_state(panels[uid]) for uid in connected}
        owners = {g.global_uuid for g, _ in plans}
        existing = {}
        for i, s in enumerate(tree.sewings):  # External seams retain fractions, order and direction.
            if s.generated_by in owners:
                existing[s.generated_by, s.generated_key] = i
            elif any(side.pattern_uuid in affected for side in s.sides):
                s.need_render_update = True
        for gen, spec in plans:  # Reconcile stable seam keys across every instance.
            current = gen.name
            panel_map = slots(tree, gen)
            expanded = {}
            for panel in spec.patterns:  # Keep the first and last landed piece for every source edge.
                by_name = expanded[panel.name] = {}
                for piece in land_pattern(panel).edges:
                    label = panel.edges[piece.source_index].name
                    first = by_name.get(label, (piece.name,))[0]
                    by_name[label] = first, piece.name
            for row in spec.seams:
                idx = existing.pop((gen.global_uuid, row.key), None)
                seam = tree.sewings.add() if idx is None else tree.sewings[idx]
                seam.get_temp_data()
                seam.generated_by, seam.generated_key = gen.global_uuid, row.key
                put_sides(seam, generated_sides(panel_map, row, expanded))
        # Move retired seams out of the linker until commit; retain their data for rollback.
        obsolete = sorted(existing.values(), reverse=True)
        for idx in obsolete:
            for side in tree.sewings[idx].sides:
                side.pattern_uuid = -1
                side.spans.clear()
        tree.refresh_collection_uuid(tree.sewings)
        for uid in affected:  # Reset section caches for each sketch reader.
            panels[uid].mark_geometry_changed()
        tree.sewings_changed([panels[u] for u in connected])
        for uid in connected:  # Reject broken seam graphs even with automatic rebuilding disabled.
            if panels[uid].sewing_error:
                raise ValueError(f"{panels[uid].name}: {panels[uid].sewing_error}")
        for uid in connected:  # Back up existing mesh data only for actual rebuilds.
            p = panels[uid]
            if p.mesh_object is not None and not bpy.context.scene.qmyi.auto_rebuild_mesh:
                continue
            if p.mesh_object is not None:
                obj = p.mesh_object
                if obj.mode != "OBJECT":
                    raise ValueError(f"{p.name}: leave mesh edit mode before updating")
                meshes[uid] = obj.data, obj.matrix_world.copy(), obj.data.name
                obj.data = obj.data.copy()
            p.generate_mesh(force=True)
            if p.mesh_pending or p.is_invalid:
                raise ValueError(f"{p.name}: {p.mesh_error or 'invalid or unmeshable'}")
            p.need_sewing_update = False
        for i, (gen, spec) in enumerate(plans):  # Publish schema and report after all mesh writes.
            current = gen.name
            parameters(gen, record, spec.params)
            owned = slots(tree, gen)
            for p in owned.values():  # Layout needs current curve bounds even with deferred meshes.
                p.calc_bbox()
            if gen.global_uuid not in old_params:
                legacy._place_outputs(tree, gen)
            else:
                # Newly requested sleeves or skirt panels start beyond existing outputs.
                added = list(gen.outputs)[old_outputs[gen.global_uuid]:]
                if added:
                    right = max((float(p.anchor[0]+p.bbox[2]) for p in owned.values()
                                 if p.global_uuid in backup), default=0.)
                    for output in added:
                        p = owned[output.slot]
                        p.anchor = right+legacy.LAYOUT_GAP-p.bbox[0], -p.bbox[1]
                        right = p.anchor[0]+p.bbox[2]
            result["instances"][i]["pending_meshes"] = sorted(
                {m.name for p in owned.values() if p.global_uuid not in removed
                 for m in p.get_connected_patterns_and_sewings()[0] if m.mesh_pending})
        for gen, spec in plans:  # Materialize all new metadata before any irreversible cleanup.
            gen.managed_digest = signature(tree, gen, obsolete, {p.name for p in spec.patterns})
        saved[key] = record
        tree.applied_sources = json.dumps(saved)
    except Exception as exc:
        sketches = {s.global_uuid: s for s in tree.sketches}
        for old_id, new_id in reversed(swaps):  # Restore IDs before linking the original seams.
            transfer_ids(sketches[old_id], sketches[new_id])
        for idx in reversed(range(old_count, len(tree.sewings))):  # Unwind appended seams first.
            erase_seam(tree, idx)
        for i, (_, data) in enumerate(original):
            if sides(tree.sewings[i]) != data:
                put_sides(tree.sewings[i], data)
        tree.refresh_collection_uuid(tree.sewings)
        for p in tree.patterns:  # Reattach original sketches and restore mesh data.
            uid = p.global_uuid
            if uid in backup:
                p.sketch_uuid = backup[uid]
                p.mark_geometry_changed()
            if uid in meshes:
                mesh, matrix, label = meshes[uid]
                obj = p.mesh_object
                bad = obj.data
                obj.data, obj.matrix_world = mesh, matrix
                if not bad.users:
                    bpy.data.meshes.remove(bad)
                mesh.name = label
        for gen in tree.generators:
            if gen.global_uuid in old_params:
                while len(gen.outputs) > old_outputs[gen.global_uuid]:
                    gen.outputs.remove(len(gen.outputs)-1)
                values, gen.managed_digest = old_params[gen.global_uuid]
                if previous["schema"] != record["schema"]:
                    gen.params.clear()
                parameters(gen, previous, json.loads(values))
        if len(tree.generators) > gen_count:
            tree.generators[gen_count].forget_uuid()
            tree.generators.remove(gen_count)
            tree.active_generator_index = active
        if len(tree.patterns) > panel_count:
            tree.remove_patterns(list(tree.patterns)[panel_count:], expand_groups=False)
        tree.remove_orphan_sketches()
        refresh_all_uuids()
        if backup:
            tree.sewings_changed([p for p in tree.patterns if p.global_uuid in backup], mark_pending=False)
        for p in tree.patterns:
            if p.global_uuid in flags:
                restore_mesh_state(p, flags[p.global_uuid])
        tree.rest_revision = rest
        raise QyapiError(f"{current}: update rolled back: {exc}") from exc
    for idx in obsolete:  # All rollback-sensitive operations have succeeded.
        erase_seam(tree, idx)
    tree.refresh_collection_uuid(tree.sewings)
    for uid, (mesh, _, label) in meshes.items():  # Retire old geometry after successful publication.
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
            panels[uid].mesh_object.data.name = label
    if removed:
        for gen, _ in plans:  # Drop only unreferenced slots, after the last validation.
            for i in reversed(range(len(gen.outputs))):
                if gen.outputs[i].pattern_uuid in removed:
                    gen.outputs.remove(i)
        tree.remove_patterns([p for p in tree.patterns if p.global_uuid in removed], expand_groups=False)
    tree.clear_edge_finder()
    tree.remove_orphan_sketches()
    refresh_all_uuids()
    sim._discard_payload()
    from .ui.panels import gc_cache
    gc_cache.refresh(tree)
    return result


def tune(tree, gen, values):
    try:
        ready()
        plan = prepare(tree, gen.component_id, single=gen, values=values)
        result = publish(tree, *plan)
        return dict(created=0, in_place=0, rebuilt=len(gen.outputs), removed=0,
                    remapped=len(result["instances"][0]["remaps"]), dropped_spans=0,
                    dropped_sewings=0, invalid_patterns=0, hook=None, update=result)
    except Exception as exc:
        gen.suppress_rebuild = True
        try:
            gen.set_values(json.loads(gen.applied_values))
        finally:
            gen.suppress_rebuild = False
        return {"error": str(exc)}


def create(tree, key, values, name=None):
    ready()
    plan = prepare(tree, key, create=True, values=values)
    publish(tree, *plan, name=name)
    return tree.generators[-1]


def arrange(tree, gen):
    from .qyapi import data
    ready()
    module, _ = library.load(tree, gen.component_id)
    if not hasattr(module, "placement"):
        raise QyapiError("This component has no 3D guide")
    panels = slots(tree, gen)
    if not unchanged(tree, gen):
        raise QyapiError("Generator outputs changed. Review attachments before arranging")
    if any(p.mesh_pending for p in panels.values()):
        raise QyapiError("Rebuild pending meshes before applying a 3D guide")
    if any(p.need_sewing_update or p.mesh_edge_index_map is None for p in panels.values()):
        from .model.pattern_mesh import restore_saved_mesh
        from .model.qianyi_project import section_grid
        # Restore only the cold stitch grids for this group, never remesh an unrelated draft.
        group = {m for p in panels.values() for m in p.get_connected_patterns_and_sewings()[0]}
        if any(m.mesh_pending for m in group):
            raise QyapiError("Rebuild pending connected meshes before arranging")
        tree.sewings_changed(group, mark_pending=False)
        for p in group:  # Verify the saved geometry before interpreting its stitch indices.
            p.calc_mesh_edge_points()
            if not restore_saved_mesh(p):
                raise QyapiError(f"{p.name}: rebuild this mesh before applying the 3D guide")
            p.meshed_grid = section_grid(p)
            p.need_sewing_update = False
    snaps = {k: data.mesh.read(p.name, ["material_xy"], project=tree.name) for k, p in panels.items()}
    pairs = {s.generated_key: data.sewing.read(i, project=tree.name)["pairs"]
             for i, s in enumerate(tree.sewings) if s.generated_by == gen.global_uuid}
    placed = module.placement(gen.values(), {k: v["material_xy"].astype(float) for k, v in snaps.items()}, pairs)
    if placed.keys() != snaps.keys():
        raise QyapiError("Placement must identify every panel")
    return data.mesh.write_many([dict(owner=s["owner"], mesh_signature=s["mesh_signature"],
                                      space="LOCAL", vertices=np.asarray(placed[k])*.001,
                                      matrix_world=np.eye(4)) for k, s in snaps.items()], project=tree.name)
