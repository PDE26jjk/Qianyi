"""Portable, resolved garment designs. No Blender imports or executable content."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from .curves import signed_area
from .land import land_pattern, landed_boundary, LandedPattern, LandedEdge


class GarmentError(ValueError):
    def __init__(self, path, reason):
        self.path = path
        super().__init__(f"{path}: {reason}")


def _check(condition, path, reason):
    if not condition:
        raise GarmentError(path, reason)


def _str(s):
    return isinstance(s, str) and bool(s.strip()) and "\x00" not in s


def _number(value, path, low=-np.inf, high=np.inf):
    _check(type(value) in (float, int) and np.isfinite(float(value)) and low <= value <= high,
           path, f"expected finite number in [{low}, {high}]")


def _array(value, shape, path):
    try:
        a = np.asarray(value)
    except (ValueError, TypeError) as exc:
        raise GarmentError(path, "expected numeric array") from exc
    _check(a.shape == shape and a.dtype.kind in "iuf" and np.isfinite(a).all(),
           path, f"expected finite numeric array {shape}")
    return a.astype(float)


def _keys(item, path, allowed):
    _check(isinstance(item, dict), path, "expected object")
    unknown = set(item).difference(allowed.split())
    _check(not unknown, path, f"unknown fields {sorted(unknown)}")
    if "source" in item:
        s = item["source"]
        _check(isinstance(s, dict) and set(s) == {"format", "version", "type", "id"}
               and all(_str(x) for x in s.values()), path + ".source", "invalid source identity")


def _index(rows, path, required=True):
    _check(isinstance(rows, list) and (rows or not required), path, "expected records")
    result = {}
    for i, row in enumerate(rows):  # JSON records have independent identities.
        key = row.get("id") if isinstance(row, dict) else None
        _check(_str(key) and key not in result, f"{path}[{i}].id", "missing or duplicate ID")
        result[key] = row
    return result


def _rest(row, at, *, fold=False, shorten=False):
    if fold:
        _number(row.get("fold_angle_rad", 0), at + ".fold_angle_rad", -np.float32(np.pi), np.float32(np.pi))
    if shorten:
        _number(row.get("shortening", 0), at + ".shortening", -np.finfo(np.float32).max,
                float(np.nextafter(np.float32(1), np.float32(0))))


def _path(path, label, outline=False):
    _keys(path, label, "id vertices edges closed hole source")
    closed = path.get("closed", outline)
    hole = path.get("hole", False)
    _check(type(closed) is bool and type(hole) is bool and (not hole or closed)
           and (not outline or (closed and not hole and path.get("id") == "outline")),
           label, "invalid path flags or outline ID")
    edges = _index(path.get("edges"), label + ".edges")
    n = len(edges) + int(not closed)
    vertices = _array(path.get("vertices"), (n, 2), label + ".vertices")
    _check(n >= (3 if closed else 2), label, "path too short")
    order = []
    for i, edge in enumerate(edges.values()):  # Each curve kind has different control fields.
        at = f"{label}.edges[{i}]"
        _keys(edge, at, "id label ends kind handles types points sewable source fold_angle_rad shortening")
        _rest(edge, at, fold=True, shorten=True)
        _check(not (outline or hole) or not edge.get("fold_angle_rad"), at, "cannot fold a boundary")
        ends = edge.get("ends")
        _check(isinstance(ends, list) and len(ends) == 2 and
               all(type(v) is int and 0 <= v < n for v in ends), at + ".ends", "invalid indices")
        order.append(ends)
        kind = edge.get("kind", "straight")
        _check(kind in ("straight", "bezier", "spline"), at, "unknown curve kind")
        _check(isinstance(edge.get("label", ""), str) and type(edge.get("sewable", True)) is bool,
               at, "invalid label or sewable flag")
        if "types" in edge:
            modes = edge["types"]
            _check(isinstance(modes, list) and len(modes) == 2
                   and all(m in ("FREE", "ALIGNED", "VECTOR") for m in modes),
                   at + ".types", "invalid handle types")
            if kind != "spline":
                _check((kind == "straight") == (modes == ["VECTOR", "VECTOR"]), at, "curve type conflict")
        if "handles" in edge or kind == "bezier":
            _array(edge.get("handles"), (2, 2), at + ".handles")
        points = edge.get("points", [])
        _check(isinstance(points, list) and bool(points) == (kind == "spline"), at, "invalid spline controls")
        if points:
            _array(points, (len(points), 2), at + ".points")
    a, b = np.asarray(order).T
    _check(np.array_equal(b[:-1], a[1:]) and (b[-1] == a[0]) == closed
           and len(np.unique(np.r_[a,b[-1]])) == n, label, "disconnected path")
    if outline:
        # Endpoints alone can be collinear on a valid curved panel. Native
        # interpolation needs the editor's own evaluator for the final check.
        if not any(e.get("kind") == "spline" for e in edges.values()):
            loop = LandedPattern(label, vertices.tolist())
            for e in edges.values():  # Each cubic owns its own control points.
                i, j = e["ends"]
                kind = e.get("kind","straight")
                handles = e["handles"] if kind == "bezier" else []
                pts = (vertices[i], *handles, vertices[j])
                loop.edges.append(LandedEdge(i, j, kind, pts))
            _check(signed_area(landed_boundary(loop, 64)) > 0, label, "expected counter-clockwise outline")
    return edges


def _side(side, label, patterns, paths):
    _keys(side, label, "pattern spans source shortening")
    _rest(side, label, shorten=True)
    pid = side.get("pattern")
    _check(_str(pid) and pid in patterns, label + ".pattern", "unknown instance")
    sketch = paths[patterns[pid]["sketch"]]
    spans = side.get("spans")
    _check(isinstance(spans, list) and spans, label, "empty sewing side")
    for i, span in enumerate(spans):  # Each run can address a different path.
        at = f"{label}.spans[{i}]"
        _keys(span, at, "path start end reverse source")
        path = span.get("path")
        _check(_str(path) and path in sketch, at, "unknown path")
        edges, closed = sketch[path]
        reverse = span.get("reverse", False)
        _check(type(reverse) is bool, at, "invalid reverse flag")
        coords = []
        for k in ("start", "end"):  # Two endpoint references per span.
            point = span.get(k)
            _check(isinstance(point, list) and len(point) == 2 and _str(point[0])
                   and point[0] in edges and edges[point[0]].get("sewable", True),
                   at + "." + k, "invalid edge")
            _number(point[1], at + "." + k, 0, 1)
            coords.append(list(edges).index(point[0]) + point[1])
        if not closed:
            _check(coords[0] != coords[1] and (coords[0] > coords[1]) == reverse,
                   at, "open paths cannot wrap")


UNITS = {"geometry": "mm", "translation": "m", "angles": "rad"}


def _validate_fabric(fid, fabric):
    at = f"fabrics.{fid}"
    _keys(fabric, at, "id name weight thickness friction stretch bending color source physical membrane_n_m flexural_unm")
    _check(_str(fabric.get("name", fid)), at, "expected a name")
    for key, minimum in (("weight",1), ("thickness",0), ("friction",0)):
        _number(fabric.get(key, minimum), at+"."+key, minimum)
    _check(type(fabric.get("physical", False)) is bool, at, "physical must be boolean")
    if "membrane_n_m" in fabric or "flexural_unm" in fabric:
        _check("physical" in fabric, at, "specify physical when storing absolute coefficients")
    for key, size, low, high in (("membrane_n_m", 3, 1., 1.e7), ("flexural_unm", 2, 1.e-6, 1.e9)):
        if key in fabric:
            a = _array(fabric[key], (size,), at+"."+key)
            _check(a.min() >= low*(1.-1.e-7) and a.max() <= high, at+"."+key, "out of range")
    for key in ("stretch", "bending", "color"):
        if key in fabric:
            a = _array(fabric[key], (3,), at+"."+key)
            _check(a.max() <= 1 and a.min() >= (.01 if key=="bending" else 0) - 1e-8, at, "out of range")


def _validate(doc):
    _keys(doc, "$", "format version units name sketches patterns fabrics sewings provenance source")
    _check(doc.get("format") == "qianyi.garment", "format", "expected qianyi.garment")
    _check(type(doc.get("version")) is int and doc["version"] == 1, "version", "unsupported version")
    _check(doc.get("units") == UNITS, "units", f"expected {UNITS}")
    _check(_str(doc.get("name", "Garment")), "name", "expected a name")
    sketches = _index(doc.get("sketches"), "sketches")
    panels = _index(doc.get("patterns"), "patterns")
    fabrics = _index(doc.get("fabrics"), "fabrics")
    seams = _index(doc.get("sewings", []), "sewings", False)
    paths = {}
    for sid, sk in sketches.items():  # Heterogeneous paths per sketch.
        at = f"sketches.{sid}"
        _keys(sk, at, "id outline internal_lines symmetry_axis symmetry_offset_mm source")
        _check(sk.get("symmetry_axis", "OFF") in ("OFF","X","Y"), at, "invalid axis")
        _number(sk.get("symmetry_offset_mm", 0), at)
        outline = _path(sk.get("outline"), at + ".outline", True)
        paths[sid] = {"outline": (outline, True)}
        for lid, line in _index(sk.get("internal_lines", []), at + ".internal_lines", False).items():
            _check(lid != "outline", at, "reserved path name")
            paths[sid][lid] = (_path(line, at + "." + lid), line.get("closed", False))
    for fid, fabric in fabrics.items():  # One schema per fabric record.
        _validate_fabric(fid, fabric)
    for pid, p in panels.items():  # Validate references before creating any instance.
        at = f"patterns.{pid}"
        _keys(p, at, "id name sketch fabric mirror anchor_mm rotation_rad grain_dir_rad granularity_mm "
              "collision_layer pressure_pa simulation_state stiffness_scale matrix_world source")
        _check(_str(p.get("name", pid)) and _str(p.get("sketch")) and p["sketch"] in sketches
               and _str(p.get("fabric")) and p["fabric"] in fabrics, at, "invalid name, sketch or fabric")
        _check(type(p.get("mirror",False)) is bool and type(p.get("collision_layer",0)) is int,
               at, "invalid mirror or layer")
        _check(p.get("simulation_state","SIMULATE") in ("SIMULATE","EXCLUDED","STIFFENED","FROZEN"),
               at, "unknown state")
        _array(p.get("anchor_mm",[0,0]), (2,), at+".anchor_mm")
        _number(p.get("granularity_mm",20), at+".granularity_mm", .5)
        _number(p.get("stiffness_scale",1), at+".stiffness_scale", 1,100)
        for key in ("rotation_rad","grain_dir_rad","pressure_pa"):
            _number(p.get(key,0), at+"."+key)
        if "matrix_world" in p:
            m = _array(p["matrix_world"], (4,4), at+".matrix_world")
            _check(np.allclose(m[3], [0,0,0,1]) and np.linalg.matrix_rank(m[:3,:3]) == 3,
                   at, "expected invertible affine placement")
    for key, seam in seams.items():  # Ordered spans are records of variable length.
        at = "sewings." + key
        _keys(seam, at, "id a b color source fold_angle_rad")
        _rest(seam, at, fold=True)
        if "color" in seam:
            rgb = _array(seam["color"], (3,), at+".color")
            _check(rgb.min() >= 0 and rgb.max() <= 1, at, "invalid RGB")
        for field in ("a", "b"):
            _side(seam.get(field), at+"."+field, panels, paths)
    return {"counts": {"sketches":len(sketches),"patterns":len(panels),"fabrics":len(fabrics),
                       "sewings":len(seams)}, "requires_engine":["self_intersection","stitch_linking","sampling"]}


@dataclass(frozen=True)
class GarmentSpec:
    """Owned, validated JSON data. Converting components never executes imported code."""
    _document: dict

    def validate(self):
        return _validate(self._document)

    @classmethod
    def from_dict(cls, value):
        try:
            _validate(value)
            doc = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
        except GarmentError:
            raise
        except (ValueError, TypeError, OverflowError) as error:
            raise GarmentError("$", "expected finite JSON data") from error
        return cls(doc)

    def to_dict(self):
        return deepcopy(self._document)

    def save(self, path):
        self.validate()
        Path(path).write_text(json.dumps(self._document, ensure_ascii=False, indent=2, allow_nan=False),
                              encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))

    @classmethod
    def from_component(cls, component):
        sketches, panels, seams, lookup = [], [], [], {}
        flipped = set()
        for p in component.patterns:  # A source edge may land as several editor edges.
            landed = land_pattern(p)
            if signed_area(landed_boundary(landed, 64)) < 0:
                flipped.add(p.name)
                landed.edges.reverse()
                for edge in landed.edges:  # Reverse geometry along with each directed reference.
                    edge.v0, edge.v1 = edge.v1, edge.v0
                    edge.points = edge.points[::-1]
            vertices = [list(v) for v in landed.vertices]
            edges = []
            for piece in landed.edges:  # Retain ordered correspondence across expansions.
                edge = dict(id=f"e{len(edges)}", ends=[piece.v0,piece.v1], kind=piece.kind,
                            label=piece.name, sewable=piece.sewable)
                if piece.kind == "bezier":
                    edge["handles"] = [list(c) for c in piece.points[1:3]]
                edges.append(edge)
                key = (p.name, p.edges[piece.source_index].name)
                first = lookup.get(key, (edge["id"],))[0]
                lookup[key] = (first, edge["id"])
            sketches.append(dict(id=p.name, outline=dict(id="outline", vertices=vertices, edges=edges)))
            panels.append(dict(id=p.name, sketch=p.name, fabric="default"))
            if p.spacing is not None:
                panels[-1]["granularity_mm"] = p.spacing
            if p.folds:
                sketches[-1]["internal_lines"] = [
                    dict(id=f.key, vertices=np.asarray(f.points, dtype=float).tolist(),
                         edges=[dict(id=f"e{i}", ends=[i, i+1], kind="straight",
                                     fold_angle_rad=float(f.angle)) for i in range(len(f.points)-1)])
                    for f in p.folds]  # One portable path per managed crease.
        def side(pid, label, reverse):
            if (pid,label) not in lookup:
                raise GarmentError("sewings", f"unknown source edge {pid}/{label}")
            first, last = lookup[pid,label]
            reverse = bool(reverse) != (pid in flipped)
            span = dict(path="outline", start=[first,0], end=[last,1], reverse=reverse)
            if reverse:
                span.update(start=[last,1], end=[first,0])
            return dict(pattern=pid, spans=[span])
        def runs(pid, entries):
            spans = []
            for entry in entries:  # Each directed run preserves its own endpoints.
                ref = side(pid, entry.edge, entry.start > entry.end)["spans"][0]
                if {entry.start, entry.end} != {0., 1.}:
                    if ref["start"][0] != ref["end"][0]:
                        raise GarmentError("sewings", "A partial run on a split curve needs explicit pieces")
                    ref["start"][1] = 1-entry.start if pid in flipped else entry.start
                    ref["end"][1] = 1-entry.end if pid in flipped else entry.end
                spans.append(ref)
            return dict(pattern=pid, spans=spans)

        from .spec import Seam
        for i, s in enumerate(component.seams):  # Source declarations refer to labels, not indices.
            if isinstance(s, Seam):
                seams.append(dict(id=f"s{i}", a=runs(s.pattern_a, s.a), b=runs(s.pattern_b, s.b)))
            else:
                seams.append(dict(id=f"s{i}", a=side(s.pattern_a,s.edge_a,False),
                                  b=side(s.pattern_b,s.edge_b,s.reverse)))
        return cls.from_dict(dict(format="qianyi.garment", version=1, units=UNITS,
                                  sketches=sketches, patterns=panels, sewings=seams,
                                  fabrics=[dict(id="default")],
                                  provenance=dict(component=component.component_id, params=component.params)))
