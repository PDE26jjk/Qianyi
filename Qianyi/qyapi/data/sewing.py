"""Authored paths and virtual seam topology in material coordinates."""
import numpy as np
from .. import _address as addr, refs
from ..errors import QyapiError
from ...model.sewing import side_pieces


def _side(tree, side):
    p = side.pattern
    oriented = []
    for sec, indices, head, tail, _, run, _ in side_pieces(side):  # Each section has a distinct span.
        rev = bool(side.spans[run].reverse)
        oriented.append({"span": run, "edge": refs._ref(tree, "edge", sec.edge, p),
                         "start": sec.end_pos if rev else sec.start_pos,
                         "end": sec.start_pos if rev else sec.end_pos,
                         "reverse": rev, "length_mm": float(sec.absolute_length()),
                         "indices": np.append(indices, tail).astype(np.int32)})
    return {"owner": refs._ref(tree, "pattern", p), "name": p.name, "mesh_signature": p.mesh_signature,
            "shortening": side.shortening, "sections": oriented, "length_mm": sum(x["length_mm"] for x in oriented)}


def _read(tree, index):
    seam = tree.sewings[index]
    panels = (seam.side1.pattern, seam.side2.pattern)
    if any(p is None or p.mesh_pending or p.is_invalid or p.mesh_edge_index_map is None
           or p.need_sewing_update for p in panels):
        raise QyapiError("Stitch grid is pending", code="MESH_PENDING", entity=index,
                         hint="Call data.mesh.rebuild() before reading pairs.")
    try:
        pairs = seam.get_stitch_data()["stitches"].astype(np.int32, order="C")
        a, b = _side(tree, seam.side1), _side(tree, seam.side2)
    except ValueError as exc:
        raise QyapiError(str(exc), code="INVALID_SEAM", entity=index) from exc
    return {"ref": refs._ref(tree, "seam", seam), "index": index, "fold_angle_rad": seam.fold_angle,
            "active": all(p.simulation_state != "EXCLUDED" for p in panels),
            "a": a, "b": b, "pairs": pairs}


def read(seam, project=None):
    """Read one seam's directed sections, owners and local [N,2] stitch pairs."""
    tree = addr.project_or_refuse(project)
    if isinstance(seam, dict):
        refs._project(seam, tree)
        seam, _ = refs._match(tree.sewings, seam, "seam")
    if not isinstance(seam, int) or not 0 <= seam < len(tree.sewings):
        raise QyapiError("Unknown seam", entity=seam)
    return _read(tree, seam)


def read_many(project=None, *, active=False):
    """Return designed seam rows or only participating seams, in design order."""
    tree = addr.project_or_refuse(project)
    return [_read(tree, i) for i, seam in enumerate(tree.sewings)  # Per-seam RNA walk.
            if not active or all(side.pattern.simulation_state != "EXCLUDED" for side in seam.sides)]


def _roots(count, pairs):
    roots = np.arange(count, dtype=np.int32)
    if pairs.size:
        while True:  # Each parallel union round depends on the previous representatives.
            a, b = roots[pairs].T
            if np.array_equal(a, b):
                break
            np.minimum.at(roots, np.maximum(a, b), np.minimum(a, b))
            while not np.array_equal(roots, roots[roots]):
                roots = roots[roots]
    return roots


def weld_map(project=None, *, mode="designed"):
    """Return virtual weld representatives and panel groups, without altering any vertices."""
    if mode == "physical":
        from .. import capabilities
        capabilities("physical_closure")
    if mode not in ("active", "designed"):
        raise QyapiError("Choose designed or active welds")
    tree = addr.project_or_refuse(project)
    panels = [p for p in tree.patterns  # Each instance contributes one local buffer.
              if mode == "designed" or p.simulation_state != "EXCLUDED"]
    if any(p.mesh_pending or p.mesh_object is None for p in panels):
        raise QyapiError("Rebuild pending meshes first", code="MESH_PENDING")
    offsets = np.r_[0, np.cumsum([len(p.mesh_object.data.vertices) for p in panels])].astype(np.int32)
    lookup = {p.global_uuid: i for i, p in enumerate(panels)}
    joins, stitches = [], []
    for row in read_many(tree.name, active=mode == "active"):  # Ragged stitch tables.
        owners = [lookup[row[k]["owner"]["id"]] for k in ("a", "b")]
        if row["pairs"].size:
            joins.append(owners)
            stitches.append(row["pairs"] + offsets[owners])
    pairs = np.vstack(stitches) if stitches else np.empty((0, 2), np.int32)
    return {"mode": mode, "owners": [refs._ref(tree, "pattern", p) for p in panels],
            "offsets": offsets, "representatives": _roots(int(offsets[-1]), pairs),
            "components": _roots(len(panels), np.asarray(joins, np.int32))}
