"""Persistent project-relative addresses. Never cache RNA wrappers across edits."""
from hashlib import blake2b
import json

from . import _address as addr
from .errors import QyapiError


def _ref(project, kind, item, owner=None):
    ref = {"project_id": int(project.global_uuid), "kind": kind, "id": int(item.global_uuid)}
    if owner is not None:
        ref["pattern_id"] = int(owner.global_uuid)
    return ref


def _match(collection, ref, kind):
    if not isinstance(ref, dict):
        raise QyapiError("Expected a reference dictionary", code="STALE_REFERENCE")
    items = [(i, item) for i, item in enumerate(collection)  # Resolve current RNA members only.
             if item.global_uuid == ref.get("id")]
    if ref.get("kind") != kind or len(items) != 1 or ref.get("id") == -1:
        raise QyapiError(f"Missing or ambiguous {kind} reference", code="STALE_REFERENCE",
                         entity=ref, hint="Refresh references from qyapi.refs.describe().")
    return items[0]


def _project(ref, project=None):
    if not isinstance(ref, dict):
        raise QyapiError("Expected a reference dictionary", code="STALE_REFERENCE")
    if project is None:
        addr.refresh()
        return _match(addr.get_all_node_tree(), {"kind": "project", "id": ref.get("project_id")}, "project")[1]
    if project.global_uuid != ref.get("project_id"):
        raise QyapiError("Reference belongs to another project", code="STALE_REFERENCE", entity=ref)
    return project


def _pattern(project, ref):
    _project(ref, project)
    return _match(project.patterns, ref, "pattern")[1]


def _paths(p):
    yield "outline", p.sketch, p.edges
    for line in p.internal_lines:  # Each internal path owns an independent edge collection.
        yield "line", line, line.edges


def _curve(e):
    return {"id": int(e.global_uuid), "label": e.name, "kind": e.kind,
            "ends": list(e.vertex_index), "p0": list(e.vertex0.co), "p1": list(e.vertex1.co),
            "handles": [list(h.co) for h in e.handles],  # RNA control records
            "types": [e.handle1_type, e.handle2_type],
            "points": [list(v.co) for v in e.spline_points]}  # RNA interpolation points


def _revision(p):
    # Include pending edits even if the last mesh still has its old signature.
    payload = [(path.global_uuid, getattr(path, "is_loop", True), getattr(path, "is_hole", False),
                [_curve(e) for e in edges]) for _, path, edges in _paths(p)]  # Nested RNA paths.
    return blake2b(json.dumps([payload, p.is_mirror, p.granularity], allow_nan=False).encode(),
                   digest_size=16).hexdigest()


def describe(pattern, project=None):
    """Read scoped instance, sketch, path, edge and seam references and material revision."""
    tree = addr.project_or_refuse(project)
    p = addr.pattern_or_refuse(tree, pattern)
    return {"pattern": _ref(tree, "pattern", p), "sketch": _ref(tree, "sketch", p.sketch),
            "geometry_revision": _revision(p),
            "paths": [{"ref": _ref(tree, kind, path, p),
                       "edges": [_ref(tree, "edge", e, p) for e in edges]}
                      for kind, path, edges in _paths(p)],  # RNA paths and their own edge records
            "sewings": [_ref(tree, "seam", s) for s in tree.sewings  # Each seam has two RNA sides.
                        if p in (s.side1.pattern, s.side2.pattern)]}


def resolve(ref):
    """Look up a saved reference after reload, undo or rename. Indices are current only."""
    tree = _project(ref)
    kind = ref.get("kind")
    row = {"project": tree.name, "ref": dict(ref)}
    if kind in ("pattern", "sketch", "seam", "fabric"):
        coll = {"pattern": tree.patterns, "sketch": tree.sketches, "seam": tree.sewings,
                "fabric": tree.fabrics}[kind]
        i, item = _match(coll, ref, kind)
        return dict(row, index=i, name=item.name)
    _, p = _match(tree.patterns, {"kind": "pattern", "id": ref.get("pattern_id")}, "pattern")
    for j, (key, path, edges) in enumerate(_paths(p)):  # Independent RNA collections.
        if key == kind and path.global_uuid == ref["id"]:
            return dict(row, pattern=p.name, path=j)
        if kind == "edge" and any(e.global_uuid == ref["id"] for e in edges):
            i, item = _match(edges, ref, kind)
            return dict(row, pattern=p.name, path=j, index=i, label=item.name)
    raise QyapiError("Path or edge no longer exists", code="STALE_REFERENCE", entity=ref)
