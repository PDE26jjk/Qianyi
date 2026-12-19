"""Material geometry in millimetres, including open internal paths."""
import numpy as np
from .. import _address as addr, refs
from ..errors import QyapiError


def read(pattern, project=None):
    """Read ordered paths, native control coordinates in mm and path lengths."""
    tree = addr.project_or_refuse(project)
    p = addr.pattern_or_refuse(tree, pattern)
    paths = []
    for kind, path, edges in refs._paths(p):  # One record per RNA path.
        records = []
        for edge in edges:  # Read individual RNA controls and their owner.
            records.append(dict(refs._curve(edge), ref=refs._ref(tree, "edge", edge, p),
                                length_mm=float(edge.length), fold_angle_rad=edge.fold_angle,
                                shortening=edge.shortening))
        paths.append({"ref": refs._ref(tree, kind, path, p), "kind": kind,
                      "closed": kind == "outline" or path.is_loop,
                      "hole": kind == "line" and path.is_hole, "edges": records,
                      "length_mm": sum(e["length_mm"] for e in records)})
    return {"owner": refs._ref(tree, "pattern", p), "geometry_revision": refs._revision(p),
            "paths": paths}


def sample(pattern, edge, fractions, *, path=0, project=None):
    """Sample an edge at normalized arc fractions in [0,1]. Path 0 is the outline."""
    tree = addr.project_or_refuse(project)
    p = addr.pattern_or_refuse(tree, pattern)
    paths = list(refs._paths(p))
    if not isinstance(path, int) or not 0 <= path < len(paths):
        raise QyapiError("Unknown path", entity=path)
    kind, line, edges = paths[path]
    if isinstance(edge, dict):
        refs._project(edge, tree)
        if edge.get("pattern_id") != p.global_uuid:
            raise QyapiError("Wrong edge owner", code="STALE_REFERENCE", entity=edge)
        _, e = refs._match(edges, edge, "edge")
    else:
        e, _ = addr.edge_or_refuse(p if not path else line, edge)
    t = np.asarray(fractions, dtype=np.float64)
    if t.ndim != 1 or not np.isfinite(t).all() or np.any((t < 0) | (t > 1)):
        raise QyapiError("Expected a vector of arc fractions in [0,1]")
    points = e.generate_render_points(1024).astype(np.float64)
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    if not arc[-1]:
        raise QyapiError("Cannot sample a zero length edge", entity=e.name)
    pos = t * arc[-1]
    xy = np.column_stack((np.interp(pos, arc, points[:, 0]), np.interp(pos, arc, points[:, 1])))
    return {"points_mm": xy.astype(np.float32), "arc_mm": pos, "fractions": t.copy(),
            "edge": refs._ref(tree, "edge", e, p), "path": refs._ref(tree, kind, line, p)}
