"""Reusable barycentric material-space correspondences with explicit outside policy."""
import hashlib
import numpy as np
from ..errors import QyapiError


def _source(snapshot):
    xy = np.ascontiguousarray(snapshot["material_xy"], dtype=np.float32)
    tri = np.asarray(snapshot["triangles"])
    if (xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all()
            or tri.ndim != 2 or tri.shape[1] != 3 or not tri.size or tri.dtype.kind not in "iu"
            or tri.max() >= len(xy) or tri.min() < 0):
        raise QyapiError("Invalid material mesh", code="INVALID_ARRAY")
    tri = np.ascontiguousarray(tri, dtype=np.int32)
    a, b, c = xy[tri].astype(np.float64).transpose(1, 0, 2)
    ab, ac = b - a, c - a
    if np.any(ab[:, 0] * ac[:, 1] == ab[:, 1] * ac[:, 0]):
        raise QyapiError("Degenerate material triangle", code="INVALID_ARRAY")
    digest = hashlib.blake2b(xy, digest_size=16)
    digest.update(tri)
    return xy, tri, digest.hexdigest()


def _project(xy, tri, pts, ids, weights, outside):
    """Closest boundary for points outside a triangulated sheet, including holes."""
    edges = tri[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    _, loc, counts = np.unique(np.sort(edges, axis=1), axis=0, return_index=True, return_counts=True)
    boundary = loc[counts == 1]
    if not len(boundary):
        raise QyapiError("No boundary for projection")
    a, b = xy[edges[boundary]].astype(np.float64).transpose(1, 0, 2)
    ab = b - a
    size = np.einsum("ij,ij->i", ab, ab)
    batch = max(1, 500000 // len(a))
    for start in range(0, len(outside), batch):  # Bound temporary point-by-boundary storage.
        row = outside[start:start+batch]
        delta = pts[row, None] - a
        t = np.clip(np.einsum("ijk,jk->ij", delta, ab) / size, 0, 1)
        delta -= t[:, :, None] * ab
        best = np.argmin(np.einsum("ijk,ijk->ij", delta, delta), axis=1)
        flat = boundary[best]
        ids[row] = flat // 3
        w = t[np.arange(len(row)), best]
        weights[row] = 0
        weights[row, flat % 3] = 1 - w
        weights[row, (flat + 1) % 3] = w


def build(source, target_xy, *, outside="reject"):
    """Map material points (mm). Outside policy: reject on apply or project to boundary."""
    from Qianyi_DP import geometry
    xy, triangles, digest = _source(source)
    query = np.array(target_xy, dtype=np.float32, order="C")
    if (outside not in ("reject", "project") or query.ndim != 2 or query.shape[1] != 2
            or not query.size or not np.isfinite(query).all()):
        raise QyapiError("Use finite [N,2] material points and reject or project")
    ids, weights = geometry.find_map_weight(xy, triangles, query, map_bounds=False)
    ids, weights = ids.copy(), weights.copy()
    valid = ((ids >= 0) & (ids < len(triangles)) & np.isfinite(weights).all(axis=1)
             & (weights.min(axis=1) >= -1e-5) & (weights.max(axis=1) <= 1.00001))
    if not valid.all():
        _project(xy, triangles, query, ids, weights, np.flatnonzero(~valid))
    faces = triangles[ids]
    mapped = np.einsum("ij,ijk->ik", weights, xy[faces])
    return {"owner": source["owner"].copy(), "mesh_signature": source["mesh_signature"],
            "digest": digest, "triangle_indices": ids, "indices": faces, "weights": weights,
            "valid": valid, "distance_mm": np.linalg.norm(mapped - query, axis=1),
            "outside": outside, "target_xy": query}


def apply(mapping, source, values, *, pins=False):
    """Transfer source vertex attributes using the same correspondence. Pins preserve isolated anchors."""
    xy, triangles, digest = _source(source)
    if (mapping["owner"] != source["owner"] or mapping["mesh_signature"] != source["mesh_signature"]
            or digest != mapping["digest"]):
        raise QyapiError("Mapping belongs to different material data", code="MESH_SIGNATURE_MISMATCH")
    if not mapping["valid"].all() and mapping["outside"] != "project":
        raise QyapiError("Target outside source", code="OUTSIDE_MATERIAL",
                         hint="Inspect valid and distance_mm or request outside='project'.")
    values = np.asarray(values)
    faces, weights = mapping["indices"], mapping["weights"]
    if not values.ndim or len(values) != len(xy) or not np.isfinite(values).all():
        raise QyapiError("Expected a finite attribute per source vertex", code="INVALID_ARRAY")
    if pins:
        from ...model.pattern_mesh import _map_pin_weights
        if values.ndim != 1 or np.any((values < 0) | (values > 1)):
            raise QyapiError("Pin weights must be a vector in [0,1]")
        best = faces[np.arange(len(faces)), np.argmax(weights, axis=1)]
        return _map_pin_weights(values, xy, triangles, mapping["target_xy"], faces, best)
    return np.einsum("ij,ij...->i...", weights, values[faces])
