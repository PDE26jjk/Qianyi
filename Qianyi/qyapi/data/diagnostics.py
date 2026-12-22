"""Indexed geometric evidence on synchronized scene poses, independent of contact kernels."""
import numpy as np
import bpy
from mathutils.bvhtree import BVHTree

from . import mesh, sewing, simulation
from .. import sim, _address as addr
from ..errors import QyapiError


def _tree(xyz, faces):
    return BVHTree.FromPolygons(xyz.tolist(),faces.tolist(),all_triangles=True)


class _DrivenSurface:
    """Only tested faces are compacted. Report indices in the original mesh."""

    def __init__(self, row, item):
        self.name = row["object"]
        self.index = row["index"]
        faces = item["triangles"].reshape(-1, 3)
        if row["role"] == "cloth":
            # Use the effective mask (including frozen panels). Attached
            # vertices follow a surface and are not direct position targets.
            fixed = simulation._direct_pins(item)
            self.face_ids = np.flatnonzero(fixed[faces].all(axis=1))
            self.used, local = np.unique(faces[self.face_ids], return_inverse=True)
            self.faces = local.reshape(-1, 3)
        else:
            self.face_ids = range(len(faces))
            self.used = slice(None)
            self.faces = faces
        self.matrix = np.array(item["obj"].matrix_world, dtype=np.float64)
        base = item.get("vertices_sim", item["vertices"]).reshape(-1, 3)
        self.initial = sim._session.targets.get(self.index, base)
        self.tree = None

    def update(self, plans):
        if self.index not in plans and self.tree is not None:
            return
        xyz = plans[self.index][1] if self.index in plans else self.initial
        world = xyz[self.used] @ self.matrix[:3, :3].T + self.matrix[:3, 3]
        if not np.isfinite(world).all() or np.any(abs(world) > np.finfo("f").max):
            raise QyapiError("Invalid world positions", code="INVALID_ARRAY", entity=self.name)
        self.tree = _tree(world, self.faces)


def inspect_fixed_motion(run_id, samples, *, first_only=False):
    """Find fully fixed cloth faces intersecting colliders at supplied poses, without stepping.

    Pass an iterable of (integer frame, targets) in increasing order. Targets
    use data.simulation.advance rows in local metres. Omitted participants
    hold their previous targets. Object transforms are sampled once on entry.
    Set first_only=True to stop after the first conflicting sample. The
    affected_faces mapping collects local cloth triangle IDs across samples.
    A null conflict count means no eligible face pair. No interpolation,
    self-contact, attachment reconstruction or solver update is performed.
    """
    sim._check_run(run_id)
    if not isinstance(first_only, bool):
        raise QyapiError("first_only must be a boolean")
    table = sim._session.prepared_summary["participants"]
    objects = sim.simulation_manager.simulated_objects
    steps = sim._session.substeps

    def check_binding():
        sim._check_run(run_id)
        if sim._session.substeps != steps:
            raise QyapiError("Run advanced during motion inspection", code="STALE_RUN")

    cloth, colliders = [], []
    for row, item in zip(table, objects):
        surface = _DrivenSurface(row, item)
        if len(surface.faces):
            group = cloth if row["role"] == "cloth" else colliders
            group.append(surface)

    eligible = bool(cloth and colliders)
    surfaces = cloth + colliders
    affected = {}
    count, previous, conflicts = 0, None, []
    try:
        samples = iter(samples)
    except TypeError as exc:
        raise QyapiError("Expected (frame, targets) samples") from exc
    for sample in samples:
        if not isinstance(sample, (list, tuple)) or len(sample) != 2:
            raise QyapiError("Expected each sample to be (frame, targets)")
        frame, targets = sample
        if isinstance(frame, bool) or not isinstance(frame, (int, np.integer)):
            raise QyapiError("Expected an integer frame")
        frame = int(frame)
        if previous is not None and frame <= previous:
            raise QyapiError("Motion frames must increase", entity=frame)
        previous = frame
        count += 1
        try:
            targets = list(targets)
        except TypeError as exc:
            raise QyapiError("Expected participant rows", entity=frame) from exc
        # A streaming producer may invalidate the binding between samples.
        check_binding()
        plans = simulation._motion(targets)
        if not eligible:
            continue
        for surface in surfaces:
            surface.update(plans)
        hits = []
        for panel in cloth:
            for body in colliders:
                pairs = panel.tree.overlap(body.tree)
                if not pairs:
                    continue
                a, b = min(pairs)
                affected.setdefault(panel.name, set()).update(int(panel.face_ids[i]) for i, _ in pairs)
                hits.append({"cloth": panel.name, "collider": body.name, "pairs": len(pairs),
                             "cloth_face": int(panel.face_ids[a]), "collider_face": int(body.face_ids[b])})
        if hits:
            conflicts.append({"frame": frame, "contacts": hits})
            if first_only:
                break
    # Exhaustion can run a generator's cleanup after its last yield.
    check_binding()
    if not count:
        raise QyapiError("Supply at least one motion sample")
    return {"samples": count, "fixed_faces": sum(len(s.faces) for s in cloth),
            "collider_faces": sum(len(s.faces) for s in colliders),
            "conflict_frames": len(conflicts) if eligible else None,
            "first_frame": conflicts[0]["frame"] if conflicts else None,
            "affected_faces": {name: sorted(ids) for name, ids in affected.items()},
            "stopped_on_hit": first_only and bool(conflicts), "conflicts": conflicts}


def _surface(xyz, faces, representatives, welded):
    """BVH hits use original coordinates. Only adjacency uses the virtual weld."""
    tree = _tree(xyz,faces)
    pairs = np.asarray(tree.overlap(tree),np.int32).reshape(-1,2)
    pairs = pairs[pairs[:,0] < pairs[:,1]]
    topology = representatives[faces] if welded else faces
    a,b = topology[pairs[:,0]],topology[pairs[:,1]]
    hits = pairs[~np.any(a[:,:,None] == b[:,None,:],axis=(1,2))]
    return tree,hits


def _closure(xyz, faces, representatives):
    tri = representatives[faces]
    edges = tri[:,[[0,1],[1,2],[2,0]]].reshape(-1,2)
    _, inv, counts = np.unique(np.sort(edges,axis=1),axis=0,return_inverse=True,return_counts=True)
    balance = np.bincount(inv.ravel(),weights=np.sign(edges[:,1]-edges[:,0]))
    collapsed = int(np.count_nonzero(edges[:,0]==edges[:,1]))
    closed = bool(len(tri) and not collapsed and np.all(counts >= 2))
    oriented = bool(closed and not np.any(balance))
    volume = None
    if oriented:
        a,b,c = (xyz.astype(np.float64)-xyz.mean(0))[tri].transpose(1,0,2)
        volume = float(np.einsum("ij,ij->",a,np.cross(b,c))/6)
    return {"closed":closed,"oriented":oriented,"boundary_edges":int(np.count_nonzero(counts==1)),
            "nonmanifold_edges":int(np.count_nonzero(counts>2)), "collapsed_edges":collapsed,
            "virtual_signed_volume_m3":volume}


def _pin_drift(panel, xyz):
    session = sim._session
    if not session.prepared:
        return None
    for info in session.prepared_summary["participants"]:  # Match this bound cloth instance.
        if info["owner"] != panel["owner"]:
            continue
        i = info["index"]
        item = sim.simulation_manager.simulated_objects[i]
        fixed = np.flatnonzero(simulation._direct_pins(item))
        if not len(fixed):
            return None
        target = session.targets.get(i,item["vertices_sim"].reshape(-1,3))[fixed]
        m = panel["matrix_world"]
        goal = target @ m[:3,:3].T + m[:3,3]
        return {"indices":fixed.astype(np.int32),"drift_mm":np.linalg.norm(xyz[fixed]-goal,axis=1)*1000}
    return None


def _owners(pairs, owners, names):
    if not len(pairs):
        return []
    indices, counts = np.unique(np.sort(owners[pairs],axis=1),axis=0,return_counts=True)
    order = np.argsort(-counts)
    return [{"a":names[indices[i,0]],"b":names[indices[i,1]],"count":int(counts[i])}
            for i in order[:10]]  # Format only the largest named pairs.


def inspect(project=None, *, adjacency="welded", intersections=True):
    """Inspect synchronized active cloth. Face indices follow panel offsets, lengths use mm."""
    sim._require_synced()
    if adjacency not in ("welded","mesh"):
        raise QyapiError("Adjacency must be welded or mesh")
    tree = addr.project_or_refuse(project)
    weld = sewing.weld_map(tree.name,mode="active")
    if not weld["owners"]:
        raise QyapiError("No participating cloth",code="NO_CLOTH")
    panels = mesh.read_many(weld["owners"],fields=["vertices","triangles","edges","matrix_world","material_xy"],
                            space="WORLD",project=tree.name)
    xyz = np.vstack([p["vertices"] for p in panels])
    starts = weld["offsets"]
    face_sizes = [len(p["triangles"]) for p in panels]
    face_offsets = np.r_[0,np.cumsum(face_sizes)].astype(np.int32)
    faces = np.vstack([p["triangles"] + start for p,start in zip(panels,starts)])
    face_owners = np.repeat(np.arange(len(panels),dtype=np.int32),face_sizes)
    names = [p["name"] for p in panels]
    bad = np.flatnonzero(~np.isfinite(xyz).all(axis=1)).astype(np.int32)
    bound = sim._session.prepared and sim._session.binding == sim._input_key()
    summary = {"project":tree.name, "source":"scene", "frame":bpy.context.scene.frame_current,
               "substeps":sim.status()["substeps"],"adjacency":adjacency,"panels":names,
               "nonfinite":len(bad),"self_pairs":None,"collider_pairs":None,
               "max_gap_mm":None,"max_fixed_drift_mm":None,"strain_p99":None,
               "worst_strain":None,"worst_gap":None,
               "closure":None,"regions":[]}
    details = {"summary":summary, "owners":weld["owners"],"face_offsets":face_offsets,
               "vertex_offsets":starts,"nonfinite_indices":bad,"panels":[],"seams":[],
               "self_pairs":None,"colliders":None}
    if bad.size:
        return details
    by_id = {}
    strains, drift = [], []
    for p in panels:  # Variable topology per panel.
        x, e, xy = p["vertices"],p["edges"],p["material_xy"]
        by_id[p["owner"]["id"]] = x
        a,b = e.T
        rest = np.linalg.norm(xy[a]-xy[b],axis=1)
        span = np.linalg.norm(x[a]-x[b],axis=1)*1000
        valid = rest>0
        strain = np.divide(span,rest,out=np.full_like(span,np.nan),where=valid)-1
        strains.append(strain[valid])
        if valid.any():
            i = int(np.argmax(np.where(valid, np.abs(strain), -1.)))
            peak = summary["worst_strain"]
            if peak is None or abs(strain[i]) > abs(peak["strain"]):
                summary["worst_strain"] = {
                    "owner": p["owner"], "name": p["name"], "mesh_signature": p["mesh_signature"],
                    "edge": i, "vertices": e[i].tolist(), "strain": float(strain[i]),
                    "rest_mm": float(rest[i]), "length_mm": float(span[i]),
                }
        pins = _pin_drift(p,x) if bound else None
        if pins is not None:
            drift.append(pins["drift_mm"].max())
        details["panels"].append({"owner":p["owner"],"name":p["name"],"edges":e,"strain":strain,
                                  "degenerate_edges":np.flatnonzero(~valid),"fixed":pins})
    for row in sewing.read_many(tree.name,active=True):  # Ordered local indices per seam.
        a,b = row["pairs"].T
        x = by_id[row["a"]["owner"]["id"]][a]
        y = by_id[row["b"]["owner"]["id"]][b]
        gap = np.linalg.norm(x-y,axis=1)*1000
        details["seams"].append({"ref":row["ref"],"pairs":row["pairs"],"gap_mm":gap})
        if len(gap):
            i = int(np.argmax(gap))
            if summary["max_gap_mm"] is None or gap[i] > summary["max_gap_mm"]:
                summary["max_gap_mm"] = float(gap[i])
                peak = {"ref": row["ref"], "index": row["index"], "pair_index": i,
                        "gap_mm": float(gap[i])}
                for side, vertex in zip(("a", "b"), row["pairs"][i]):
                    part = row[side]
                    peak[side] = {"name": part["name"], "owner": part["owner"],
                                  "mesh_signature": part["mesh_signature"], "vertex": int(vertex)}
                summary["worst_gap"] = peak
    strain = np.concatenate(strains)
    summary.update(strain_p99=float(np.percentile(abs(strain),99)) if len(strain) else None,
                   max_fixed_drift_mm=float(max(drift)) if drift else None,
                   closure=_closure(xyz,faces,weld["representatives"]))
    if intersections:
        surf, hits = _surface(xyz,faces,weld["representatives"],adjacency=="welded")
        details["self_pairs"] = hits
        summary.update(self_pairs=len(hits),regions=_owners(hits,face_owners,names))
        deps = bpy.context.evaluated_depsgraph_get()
        colliders = []
        for obj in bpy.data.objects:  # One BVH per evaluated collision mesh.
            if obj.type!="MESH" or not obj.qmyi_simulation_props.participate_in_simulation:
                continue
            if obj.qmyi_simulation_props.is_pattern_mesh:
                continue
            ev = obj.evaluated_get(deps)
            v = mesh._array(ev.data.vertices,"co",3,np.float32)
            m = np.array(ev.matrix_world)
            tri = mesh._array(ev.data.loop_triangles,"vertices",3,np.int32)
            if bound:
                for info in sim._session.prepared_summary["participants"]:  # Match the simulated view.
                    if info["role"]=="collider" and info["object"]==obj.name:
                        v = sim._session.targets.get(info["index"],v)
                        break
            if not len(tri):
                continue
            if not np.isfinite(v).all() or not np.isfinite(m).all():
                raise QyapiError("Nonfinite collider coordinates", code="INVALID_ARRAY", entity=obj.name)
            other = _tree(v @ m[:3,:3].T+m[:3,3],tri)
            pairs = np.asarray(surf.overlap(other),np.int32).reshape(-1,2)
            colliders.append({"name":obj.name,"pairs":pairs,
                              "panels":face_owners[pairs[:,0]].copy()})
        details["colliders"] = colliders
        summary["collider_pairs"] = sum(len(c["pairs"]) for c in colliders)
    return details
