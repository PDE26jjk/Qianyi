"""Sewings: create, read, recolour and remove seams.

The direction of a seam is the add-on's own: both calls here forward to the
sewing the editor uses, including its two flags, and derive nothing themselves.
An edge is named as ``(pattern, index)`` or ``(pattern, label)``.
"""

from __future__ import annotations

from . import _address as address
from .errors import QyapiError
from ..model.qianyi_project import edge_point_at, normalize_sewing_color


@address.authoring
def mirror(index, project=None):
    """Create the reflected counterpart of one existing sewing."""
    from ..model.symmetry import mirrored_seam, GeometryRefused
    project = address.project_or_refuse(project)
    if not 0 <= int(index) < len(project.sewings):
        raise QyapiError("No sewing at that index")
    try:
        sewing = mirrored_seam(project.sewings[int(index)])
    except GeometryRefused as exc:
        raise QyapiError(str(exc)) from exc
    return _created(project, sewing, "mirror sewing")


def list(project=None):  # noqa: A001 - the surface's name for this call
    """Every seam in the project, both sides of each."""
    project = address.project_or_refuse(project)
    return address.jsonify({"project": project.name,
                            "sewings": address.sewing_entries(project)})


def of(pattern, project=None):
    """The seams that touch one pattern, plus that pattern's side of each."""
    project = address.project_or_refuse(project)
    target = address.pattern_or_refuse(project, pattern)
    return address.jsonify({"pattern": target.name,
                            "sewings": address.sewing_entries(project, target)})


@address.authoring
def sew(edge_a, edge_b, flip=False, color=None, project=None):
    """Stitch two edges with the add-on's own one-to-one sewing.

    The flag is that sewing's own: off pairs each edge's first point, on pairs
    the first edge's first point with the second edge's second. It is passed
    straight through and nothing about the direction is decided here.
    """
    project = address.project_or_refuse(project)
    first, first_index, first_pattern = _resolve(project, edge_a)
    second, second_index, second_pattern = _resolve(project, edge_b)
    sewing = project.add_sewing1to1(first, second, reverse=bool(flip), color=color,
                                    pattern1=first_pattern, pattern2=second_pattern)
    return _created(project, sewing,
                    f"sew {first_pattern.name}[{first_index}] to "
                    f"{second_pattern.name}[{second_index}]")


@address.authoring
def sew_at(pattern_a, edge_a, position_a, pattern_b, edge_b, position_b,
           color=None, project=None):
    """Stitch two edges from a position (0..1) on each, the way a click would.

    The positions pick the end of their edge, and the add-on's own click-based
    sewing decides the direction from there.
    """
    project = address.project_or_refuse(project)
    first, first_index, first_pattern = _resolve(project, (pattern_a, edge_a))
    second, second_index, second_pattern = _resolve(project, (pattern_b, edge_b))
    sewing = _stitch(project, (first, first_pattern), float(position_a),
                     (second, second_pattern), float(position_b), color)
    return _created(project, sewing,
                    f"sew {first_pattern.name}[{first_index}] to "
                    f"{second_pattern.name}[{second_index}]")


@address.authoring
def set_color(index, color, project=None):
    """Recolour one seam."""
    project = address.project_or_refuse(project)
    sewing = _sewing_at(project, index)
    sewing.color = normalize_sewing_color(color)
    address.write_done(f"recolour a sewing of {project.name}")
    return address.jsonify(address.sewing_entry(project, sewing, int(index)))


@address.authoring
def add_span(index, side, pattern, edge, end_edge=None, pos1=0.0, pos2=1.0,
             reverse=False, project=None):
    """Append one drawn run to a side of a seam, and report the new mapping.

    `side` is 1 or 2 and the run is appended after the ones already there, which
    is the order the side is stitched in. `edge` and `end_edge` are named the way
    every other edge is: an index or a label of `pattern`. The report says how
    many runs each side holds, the stitch count the mapping has now, how many
    pairs that changed, and any reason the seam cannot be paired.
    """
    project = address.project_or_refuse(project)
    target = address.pattern_or_refuse(project, pattern)
    sewing = _sewing_at(project, index)
    if int(side) not in (1, 2) or sewing.sides[int(side) - 1].pattern != target:
        raise QyapiError("A run must use the pattern of the selected sewing side")
    line1, _index = address.edge_or_refuse(target, edge)
    line2, _index = address.edge_or_refuse(target, end_edge if end_edge is not None
                                           else edge)
    report = project.add_sewing_span(index, side, line1, float(pos1), line2,
                                     float(pos2), bool(reverse))
    address.write_done(f"add a drawn run to a sewing of {project.name}")
    return address.jsonify(report)


@address.authoring
def remove_span(index, side, span, project=None):
    """Drop one drawn run from a side of a seam, and report the new mapping."""
    project = address.project_or_refuse(project)
    report = project.remove_sewing_span(index, side, span)
    address.write_done(f"remove a drawn run from a sewing of {project.name}")
    return address.jsonify(report)


@address.authoring
def move_span(index, side, span, offset, project=None):
    """Move one drawn run earlier (a negative offset) or later in the order."""
    project = address.project_or_refuse(project)
    report = project.move_sewing_span(index, side, span, offset)
    address.write_done(f"reorder a sewing of {project.name}")
    return address.jsonify(report)


@address.authoring
def remove(index, project=None):
    """Remove one seam."""
    project = address.project_or_refuse(project)
    sewing = _sewing_at(project, index)
    entry = address.sewing_entry(project, sewing, int(index))
    # The project's own removal: it links the seams that are left again (and lets
    # the guard look at them), which a bare `sewings.remove()` would leave stale.
    project.remove_sewing(int(index))
    address.write_done(f"remove a sewing of {project.name}")
    entry["removed"] = True
    entry["sewings_left"] = len(project.sewings)
    return address.jsonify(entry)


# --- internals -------------------------------------------------------------

def _sewing_at(project, index):
    index = int(index)
    if not 0 <= index < len(project.sewings):
        raise QyapiError(f"the project has {len(project.sewings)} sewings",
                         (f"index {index} is out of range",
                          "qyapi.sewings.list() has the indexes"))
    return project.sewings[index]


def _resolve(project, reference):
    """An edge from ``(pattern, index_or_label)``; returns (edge, index, pattern)."""
    try:
        pattern_name, edge_reference = reference
    except Exception as error:
        raise QyapiError(
            f"an edge is named as (pattern, index) or (pattern, label), got {reference!r}"
        ) from error
    pattern = address.pattern_or_refuse(project, pattern_name)
    edge, index = address.edge_or_refuse(pattern, edge_reference)
    return edge, index, pattern


def _stitch(project, first, first_position, second, second_position, color):
    """The add-on's own sewing, given the two edge ends the caller selected.

    `edge_point_at` is the add-on's helper for "the end this position refers
    to"; the sewing then decides the direction from the two points, which is
    what it does when the editor clicks them. Each edge is passed with the pattern
    the position was asked on: one edge serves its whole instance chain, so the
    pair of patterns is what says which members are being stitched.
    """
    edge_a, pattern_a = first
    edge_b, pattern_b = second
    point_a = edge_point_at(edge_a, float(first_position))
    point_b = edge_point_at(edge_b, float(second_position))
    return project.add_sewing1to1_from_points(edge_a, point_a, edge_b, point_b,
                                              color=color, pattern1=pattern_a,
                                              pattern2=pattern_b)


def _created(project, sewing, message):
    if sewing is None:
        reason = getattr(project, "last_sewing_error", "") or "unknown reason"
        raise QyapiError(f"that seam was refused: {reason}",
                         ("the add-on refuses a seam whose two edges overlap",
                          "or whose side has no sections to stitch",
                          "qyapi.patterns.get() shows the edges of a pattern"))
    address.write_done(message)
    return address.jsonify(address.sewing_entry(project, sewing, sewing.get_index()))


def _checked_side(tree, description):
    from .garments import _runs, _identity
    if not isinstance(description, dict) or not description.get("spans"):
        raise QyapiError("A sewing side requires a pattern and spans", code="INVALID_SEAM")
    p = address.pattern_or_refuse(tree, description.get("pattern"))
    from collections.abc import Sequence
    if not isinstance(description["spans"], Sequence) or isinstance(description["spans"],str):
        raise QyapiError("Expected a sequence of spans", code="INVALID_SEAM")
    runs = _runs(p, description)
    for i, (first, a, last, b, reverse) in enumerate(runs):  # Validate authored spans.
        span = description["spans"][i]
        if (set(span)-{"path","start","end","reverse"} or type(reverse) is not bool
                or len(span["start"]) != 2 or len(span["end"]) != 2
                or any(type(v) not in (int,float) or not 0 <= v <= 1 for v in (a,b))):
            raise QyapiError("Invalid span fields or fractions", code="INVALID_SEAM", entity=i)
        if span["path"] != "outline":
            path = next(line for line in p.internal_lines if _identity(line,"l")["id"] == span["path"])
            if not path.is_loop:
                start = first.get_index() + a
                end = last.get_index() + b
                if start == end or (start > end) != reverse:
                    raise QyapiError("Open spans cannot wrap", code="INVALID_SEAM", entity=i)
    return p, runs


@address.authoring
def create_many(rows, project=None):
    """Create ordered seam records in one validated batch. Fractions use arc length in [0,1]."""
    from . import sim, refs
    from .garments import _identity, _tag
    tree = address.project_or_refuse(project)
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first", code="RUN_ACTIVE")
    plans = []
    ids = {_identity(s, "s")["id"] for s in tree.sewings}
    for i, row in enumerate(rows):  # Preflight the entire ragged batch.
        if not isinstance(row,dict) or set(row)-{"a","b","id","color"}:
            raise QyapiError("Invalid seam record", code="INVALID_SEAM", entity=i)
        if "id" in row:
            if not isinstance(row["id"], str) or not row["id"] or row["id"] in ids:
                raise QyapiError("Expected unique seam ID", code="INVALID_SEAM", entity=i)
            ids.add(row["id"])
        plans.append((row,_checked_side(tree,row.get("a")), _checked_side(tree,row.get("b"))))
    if not plans:
        raise QyapiError("Expected at least one seam")
    start = len(tree.sewings)
    before = [(p, p.mesh_pending, p.need_sewing_update) for p in tree.patterns]
    try:
        for row,(a,ra),(b,rb) in plans:  # Each span set owns one sewing.
            s = tree.add_sewing_spans(ra,rb,update=False,pattern1=a,pattern2=b,color=row.get("color"))
            if s is None:
                raise ValueError(tree.last_sewing_error)
            s.get_temp_data()
            s.side1.get_temp_data()
            s.side2.get_temp_data()
            if "id" in row:
                _tag(s,row)
        tree.refresh_collection_uuid(tree.sewings)
        tree.sewings_changed({p for _,(a,_),(b,_) in plans for p in (a,b)})
        for j in range(start,len(tree.sewings)):  # Resolve fresh RNA wrappers.
            tree.sewings[j].update()
    except Exception as exc:
        for j in range(len(tree.sewings)-1,start-1,-1):  # Remove staged seams only.
            tree.sewings[j].forget_identity()
            tree.sewings.remove(j)
        tree.refresh_collection_uuid(tree.sewings)
        tree.sewings_changed([p for p,_,_ in before],mark_pending=False)
        for p,pending,needed in before:  # Restore previous sampling flags.
            p.mesh_pending, p.need_sewing_update = pending, needed
        raise QyapiError(str(exc),code="INVALID_SEAM",entity=row.get("id",start)) from exc
    sim._discard_payload()
    address.write_done("create sewing batch")
    return {"sewings":[refs._ref(tree,"seam",tree.sewings[i]) for i in range(start,len(tree.sewings))]}


@address.authoring
def create(a, b, color=None, project=None):
    """Sew directed outline or internal spans on two named instances in one operation."""
    return create_many([{"a":a,"b":b,"color":color}], project)["sewings"][0]


def _change(index, side, description, project):
    from . import sim
    tree = address.project_or_refuse(project)
    sw, target = tree._sewing_side(index,side)
    if target is None:
        raise QyapiError(tree.last_sewing_error)
    if sim.status()["live_running"]:
        raise QyapiError("Stop the live run first",code="RUN_ACTIVE")
    if description is None:
        edit = target.turn_round
    else:
        p, runs = _checked_side(tree,description)
        if p != target.pattern:
            raise QyapiError("Replacement belongs to a different instance", code="INVALID_SEAM")
        def edit():
            target.clear_spans()
            for run in runs:  # Preserve authored span order.
                target.add_span(*run)
    try:
        result = tree._change_span(sw,target,"replace_side" if description else "reverse",edit)
    except ValueError as exc:
        raise QyapiError(str(exc), code="INVALID_SEAM", entity=index) from exc
    sim._discard_payload()
    address.write_done("edit sewing side")
    return address.jsonify(result)


@address.authoring
def replace_side(index, side, description, project=None):
    """Replace all runs on side 1 or 2 of a seam, retaining its instance."""
    return _change(index,side,description,project)


@address.authoring
def reverse(index, side=2, project=None):
    """Reverse both span order and traversal on side 1 or 2."""
    return _change(index,side,None,project)


def measure(index, project=None):
    """Return directed side lengths in mm and the B/A ratio for a synchronized seam."""
    from .data.sewing import read
    row = read(index,project)
    a,b = row["a"]["length_mm"],row["b"]["length_mm"]
    return {"a_mm":a,"b_mm":b,"ratio":b/a if a else None,"stitch_count":len(row["pairs"])}


@address.authoring
def set_rest(index, *, fold_angle_rad=None, shortening_a=None, shortening_b=None, project=None):
    """Edit a seam by index or stable ref. One signed fold in radians and two shortening fractions."""
    from . import _rest, refs
    tree = address.project_or_refuse(project)
    if isinstance(index, dict):
        refs._project(index, tree)
        index, sw = refs._match(tree.sewings, index, "seam")
    elif type(index) is int:
        sw = _sewing_at(tree, index)
    else:
        raise QyapiError("Expected a seam index or reference")
    if len(sw.sides) != 2 or sw.pattern1 is None or sw.pattern2 is None:
        raise QyapiError("Missing sewing side", code="INVALID_SEAM")
    changed = _rest.apply([(sw, "fold_angle", fold_angle_rad), (sw.side1, "shortening", shortening_a),
                           (sw.side2, "shortening", shortening_b)])
    if changed:
        address.write_done("edit sewing rest settings")
    return {"ref": refs._ref(tree, "seam", sw), "index": index, "updated": changed,
            "patterns": [sw.pattern1.name, sw.pattern2.name], "fold_angle_rad": sw.fold_angle,
            "shortening_a": sw.side1.shortening, "shortening_b": sw.side2.shortening}
