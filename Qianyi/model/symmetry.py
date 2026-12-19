"""Full-contour symmetry in Sketch millimetres. Plans never own Blender data."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from copy import deepcopy
import math
import secrets

import numpy as np

from .. import global_data
from ..utilities.geometric_operation import generate_curve_points
from ..utilities.curve_fit import cumulative_length, fit_control_points, slice_by_arc_length
from .pattern_geometry import GeometryRefused, FIT_TOLERANCE_MM, MERGE_THRESHOLD_MM
from .pattern import boundary_self_intersection
from .generator import generation_lock

EPS = 1.e-4
VECTOR = ("VECTOR", "VECTOR")


def rotation(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array(((c, -s), (s, c)))


@dataclass
class Edge:
    uid: int
    # Start, first handle, interpolating points, second handle, end.
    ids: list[int]
    types: tuple = VECTOR
    name: str = ""
    fold_angle: float = 0.
    shortening: float = 0.

    @property
    def start(self):
        return self.ids[0]

    @property
    def end(self):
        return self.ids[-1]


@dataclass
class Chain:
    edges: list[Edge]
    uid: int = 0
    loop: bool = True
    hole: bool = False
    name: str = ""


@dataclass
class Shape:
    points: dict = field(default_factory=dict)
    chains: list[Chain] = field(default_factory=list)
    used: set = field(default_factory=set)

    def new(self):
        # Reserve identities in the candidate only, including across cancelled previews.
        while True:
            uid = secrets.randbelow(999_999_999) + 1
            if uid != 255 and uid not in self.used and uid not in global_data.uuid2obj:
                self.used.add(uid)
                return uid

    def point(self, xy, uid=None):
        key = self.new() if uid is None or uid == -1 else uid
        self.points[key] = np.asarray(xy, dtype=float).copy()
        return key

    def straight(self, a, b):
        return Edge(self.new(), [a, self.point(self.points[a]), self.point(self.points[b]), b])

    def edges(self):
        return {e.uid: e for chain in self.chains for e in chain.edges}

    def samples(self, edge, count=1024):
        xy = self.points
        pts = np.array([xy[k] for k in [edge.start, *edge.ids[2:-2], edge.end]])
        if np.any(np.linalg.norm(np.diff(pts, axis=0), axis=1) < EPS):
            raise GeometryRefused("A curve has coincident control points")
        handles = [None if kind == "VECTOR" else xy[k]
                   for kind, k in zip(edge.types, (edge.ids[1], edge.ids[-2]))]
        return np.asarray(generate_curve_points(pts, *handles, count), dtype=float)

    def poly(self, chain, count=1024):
        chunks = [self.samples(e, count)[:-1] for e in chain.edges]
        return np.vstack([*chunks, self.points[chain.edges[-1].end]])

    def transform(self, matrix):
        keys = list(self.points)
        self.points.update(zip(keys, np.array(list(self.points.values())) @ matrix.T))

    def split(self, edge, cuts):
        """Return pieces and their intervals on the original arc-length parameter."""
        if len(cuts) == 0:
            return [edge], [(0., 1., edge.uid)]
        points = self.samples(edge)
        lengths = cumulative_length(points)
        fractions = np.r_[0., np.unique(cuts), 1.]
        if np.any(np.diff(fractions) * lengths[-1] < EPS):
            raise GeometryRefused("Split too close to a corner or another split")
        params = np.interp(fractions * lengths[-1], lengths, np.linspace(0., 1., len(points)))
        xy = self.points
        a, b = xy[edge.start], xy[edge.end]
        cubic = len(edge.ids) == 4 and edge.types != VECTOR
        if cubic:
            h = a if edge.types[0] == "VECTOR" else xy[edge.ids[1]]
            k = b if edge.types[1] == "VECTOR" else xy[edge.ids[-2]]
            t = params[:, None]
            s = 1 - t
            knots = s**3*a + 3*s*s*t*h + 3*s*t*t*k + t**3*b
            tangent = s*s*(h-a) + 2*s*t*(k-h) + t*t*(b-k)
        else:
            knots = np.column_stack([np.interp(fractions * lengths[-1], lengths, p) for p in points.T])
        ends = [edge.start, *[self.point(p) for p in knots[1:-1]], edge.end]
        pieces, intervals = [], []
        for i, (lo, hi) in enumerate(zip(fractions, fractions[1:])):  # One authored curve per interval.
            p = self.straight(ends[i], ends[i+1])
            p.fold_angle, p.shortening = edge.fold_angle, edge.shortening
            if i == 0:
                p.uid, p.name, p.ids[1] = edge.uid, edge.name, edge.ids[1]
            if i == len(ends)-2:
                p.ids[-2] = edge.ids[-2]
            if cubic:
                dt = params[i+1] - params[i]
                xy[p.ids[1]] = knots[i] + dt*tangent[i]
                xy[p.ids[-2]] = knots[i+1] - dt*tangent[i+1]
                p.types = (edge.types[0] if i == 0 else "ALIGNED",
                           edge.types[1] if i == len(ends)-2 else "ALIGNED")
            elif len(edge.ids) > 4:
                part = slice_by_arc_length(points, lengths[-1]*lo, lengths[-1]*hi)
                self.fit(p, part)
            pieces.append(p)
            intervals.append((float(lo), float(hi), p.uid))
        return pieces, intervals

    def fit(self, edge, samples):
        controls, ok, _ = fit_control_points(samples, FIT_TOLERANCE_MM, 32)
        if not ok:
            raise GeometryRefused("Curve fit exceeds the pattern tolerance")
        edge.ids[2:-2] = [self.point(co) for co in controls[1:-1]]
        edge.types = VECTOR


def read(sketch):
    """Snapshot references by identity before any collection can shift."""
    shape = Shape()
    vertices = [shape.point(v.co, v.global_uuid) for v in sketch.vertices]
    for chain in [sketch, *sketch.internal_lines]:  # Each RNA chain has its own edge order.
        edges = []
        for e in chain.edges:  # Preserve handle and spline identities too.
            a, b = e.vertex_index
            def handle(i):
                if i < len(e.handles):
                    h = e.handles[i]
                    return shape.point(h.co, h.global_uuid)
                return shape.point(shape.points[vertices[(a,b)[i]]])
            ids = [vertices[a], handle(0), *[shape.point(v.co, v.global_uuid)
                                              for v in e.spline_points], handle(1), vertices[b]]
            edges.append(Edge(e.global_uuid, ids, (e.handle1_type, e.handle2_type), e.name,
                              e.fold_angle, e.shortening))
        if edges:
            shape.chains.append(Chain(edges) if chain == sketch else
                                Chain(edges, chain.global_uuid, chain.is_loop, chain.is_hole, chain.name))
    if not shape.chains or shape.chains[0].uid:
        raise GeometryRefused("Draw a closed pattern first")
    shape.used.update(shape.points)
    shape.used.update(shape.edges())
    shape.used.update(c.uid for c in shape.chains)
    return shape


@dataclass(frozen=True)
class Axis:
    name: str
    offset: float

    @property
    def normal(self):
        return 1 if self.name == 'X' else 0

    def distance(self, p):
        return np.asarray(p)[..., self.normal] - self.offset

    def sign(self, p):
        d = self.distance(p)
        return 0 if abs(d) <= EPS else (1 if d > 0 else -1)

    def reflect(self, points):
        a = np.array(points, dtype=float, copy=True)
        a[..., self.normal] = 2*self.offset - a[..., self.normal]
        return a

    def vector(self, delta):
        v = np.array(delta, dtype=float, copy=True)
        v[self.normal] *= -1
        return v


def enabled(pattern):
    return pattern is not None and pattern.sketch is not None and pattern.sketch.symmetry_axis != 'OFF'


def axis_of(pattern):
    sketch = pattern.require_sketch()
    return Axis(sketch.symmetry_axis, sketch.symmetry_offset)


def check_lock(pattern):
    reason = generation_lock(pattern.project, pattern)
    if reason:
        raise GeometryRefused(reason)


def placement(pattern, axis):
    check_lock(pattern)
    if axis not in ('X', 'Y'):
        raise GeometryRefused("Choose X (horizontal) or Y (vertical)")
    shape = read(pattern.require_sketch())
    angle = pattern.rotation * (-1 if pattern.is_mirror else 1)
    shape.transform(rotation(angle))
    outer = shape.poly(shape.chains[0])
    center = (outer.min(0) + outer.max(0)) * .5
    return shape, Axis(axis, float(center[1 if axis == 'X' else 0])), angle


def cursor_side(pattern, axis, view, bake=0.):
    return axis.sign(rotation(bake) @ pattern.view_to_pattern_pos(view))


def _crossings(shape, edge, axis):
    points = shape.samples(edge)
    d = axis.distance(points)
    far = np.flatnonzero(np.abs(d) > EPS)
    if not len(far):
        return None
    a, b = far[:-1], far[1:]
    hits = d[a]*d[b] < 0
    if np.any((b-a > 1) & ~hits):
        raise GeometryRefused("A curve touches the centerline without crossing it")
    a, b = a[hits], b[hits]
    lengths = cumulative_length(points)
    x = lengths[a] - d[a]*(lengths[b]-lengths[a])/(d[b]-d[a])
    return (x / lengths[-1]).tolist()


def _oriented_run(edges, positive, loop):
    """One contiguous directed run, preserving the cyclic origin if possible."""
    if not any(positive):
        return []
    if all(positive):
        return edges[:]
    live = np.asarray(positive, dtype=bool)
    starts = np.flatnonzero(live & ~np.r_[live[-1] if loop else False, live[:-1]])
    if len(starts) != 1:
        raise GeometryRefused("The centerline cuts more than one separate arc")
    i = int(starts[0])
    return (edges[i:] + edges[:i])[:int(live.sum())]


def _pair_edges(pairs, vertices, e, f):
    pairs[e.uid], pairs[f.uid] = f.uid, e.uid
    if len(e.ids) != len(f.ids):
        raise GeometryRefused("The two halves have different curve topology")
    for a, b in zip(e.ids, reversed(f.ids)):  # One identity per stored control.
        vertices[a], vertices[b] = b, a


def counterparts(shape, axis):
    """Temporary correspondence from the directed perimeter and ordered line pairs."""
    pairs, vertices, lines = {}, {}, {}
    todo = iter(shape.chains)
    for chain in todo:  # Each derived chain is adjacent to its source.
        edges = chain.edges
        signs = [axis.sign(shape.points[e.start]) for e in edges]
        if not chain.loop:
            signs.append(axis.sign(shape.points[edges[-1].end]))
        if not any(signs) and chain.uid and all(
                np.max(np.abs(axis.distance(shape.samples(e)))) < EPS for e in edges):
            for e in edges:
                pairs[e.uid] = e.uid
                vertices.update((i, i) for i in e.ids)
            lines[chain.uid] = chain.uid
            continue
        if chain.uid and 0 not in signs and min(signs) == max(signs):
            other = next(todo, None)
            if other is None or len(other.edges) != len(edges):
                raise GeometryRefused("An internal line has no reflected chain")
            lines[chain.uid], lines[other.uid] = other.uid, chain.uid
            first, second = edges, other.edges
        else:
            lines[chain.uid] = chain.uid
            if chain.loop:
                on = [i for i, s in enumerate(signs) if not s]
                if len(on) != 2 or on[1]-on[0] != len(edges)//2:
                    raise GeometryRefused("The two center junctions do not separate matching chains")
                i = on[0]
                edges = edges[i:] + edges[:i]
            if len(edges) % 2:
                raise GeometryRefused("Incomplete symmetric chain")
            first, second = edges[:len(edges)//2], edges[len(edges)//2:]
        for e, f in zip(first, reversed(second)):  # Pair by traversal, never by vertex-pool index.
            _pair_edges(pairs, vertices, e, f)
    return pairs, vertices, lines

class Plan:
    """One proposal, detached from the authored collections until commit."""

    def __init__(self, pattern, axis=None):
        check_lock(pattern)
        self.pattern = pattern
        if axis:
            self.shape, self.axis, self.bake = placement(pattern, axis)
        else:
            self.axis, self.bake = axis_of(pattern), 0.
            if self.axis.name == 'OFF':
                raise GeometryRefused("Enable symmetric editing first")
            self.shape = read(pattern.require_sketch())
        self.original = deepcopy(self.shape)
        self.old = self.original.edges()
        self.pairs, self.vertices, self.lines = ({}, {}, {}) if axis else counterparts(self.original, self.axis)
        self.remap = {}
        self.lost = []
        self.activation = bool(axis)
        self.side = 0

    def record(self, uid, intervals):
        self.remap[uid] = intervals

    def split(self, uid, fractions, at=None):
        for chain in self.shape.chains:  # A split belongs to a single directed chain.
            for index, edge in enumerate(chain.edges):
                if edge.uid != uid:
                    continue
                pieces, intervals = self.shape.split(edge, fractions)
                if at is not None:
                    self.shape.points[pieces[0].end] = np.array(at, float)
                chain.edges[index:index+1] = pieces
                self.record(uid, intervals)
                return pieces
        raise GeometryRefused("The requested edge is no longer present")

    def edge_side(self, edge):
        xy = self.original.points
        return self.axis.sign(xy[edge.start]) or self.axis.sign(xy[edge.end]) or self.axis.sign(
            self.original.samples(edge).mean(0))

    def choose(self, ids, cursor=0):
        signs = set()
        for uid in ids:  # Controls use their edge's half even outside its convex hull.
            if uid in self.old:
                signs.add(self.edge_side(self.old[uid]))
            elif uid in self.original.points:
                signs.add(self.axis.sign(self.original.points[uid]))
        signs.discard(0)
        if len(signs) == 1:
            return signs.pop()
        if not cursor and signs:
            raise GeometryRefused("Move the cursor to the side to edit")
        return cursor or 1

    def normalize(self, ids, side):
        out = set()
        for uid in ids:  # Resolve selected RNA identities only once per command.
            if uid in self.old:
                which = self.edge_side(self.old[uid])
                peer = self.pairs[uid]
            else:
                which = self.axis.sign(self.original.points[uid])
                peer = self.vertices[uid]
            out.add(peer if which == -side else uid)
        return out

    def _partition(self, chain, side):
        xy = self.shape.points
        edges, signs = [], []
        for edge in chain.edges:  # Split every crossing before collecting the two directed paths.
            cuts = _crossings(self.shape, edge, self.axis)
            if cuts is None:
                if not chain.uid or chain.loop:
                    raise GeometryRefused("Edge overlaps the centerline")
                signs.append(0)
                edges.append(edge)
                continue
            if cuts and not self.activation and edge.uid in self.old:
                raise GeometryRefused("This edit would cross the locked centerline")
            pieces, intervals = self.shape.split(edge, cuts)
            if cuts:
                self.record(edge.uid, intervals)
            for i, piece in enumerate(pieces):
                for key in (piece.start, piece.end):
                    if not self.axis.sign(xy[key]) or (key == piece.start and i > 0) or (
                            key == piece.end and i < len(pieces)-1):
                        xy[key][self.axis.normal] = self.axis.offset
                d = self.axis.distance(self.shape.samples(piece))
                if d.min() < -EPS and d.max() > EPS:
                    raise GeometryRefused("A curve crosses the centerline more than once")
                signs.append(1 if d.max() > EPS else -1)
                edges.append(piece)
        if not signs:
            raise GeometryRefused("Empty line")
        if not any(signs):
            return edges, [], True
        if 0 in signs:
            raise GeometryRefused("An internal line only partly overlaps the axis")
        on = sum(not self.axis.sign(xy[e.start]) for e in edges)
        if not chain.loop:
            on += int(not self.axis.sign(xy[edges[-1].end]))
        if chain.uid == 0 and (on != 2 or min(signs) == max(signs)):
            raise GeometryRefused("The outline needs two distinct centerline crossings")
        if chain.uid and (on > (2 if chain.loop else 1) or (chain.loop and on == 1)):
            raise GeometryRefused("This internal line cannot be joined uniquely across the center")
        kept = _oriented_run(edges, [s == side for s in signs], chain.loop)
        opposite = _oriented_run(edges, [s != side for s in signs], chain.loop)
        return kept, opposite, False

    def _pair_existing(self, kept, other, *, partial=False):
        # Compare ordered paths from their junctions. A different sleeve or dart
        # must not discard a proven match on an unrelated hem.
        def matches(e, f):
            if len(e.ids) != len(f.ids):
                return False
            a = self.axis.reflect(self.shape.samples(e, 64))
            b = self.shape.samples(f, 64)[::-1]
            return a.shape == b.shape and np.max(np.abs(a-b)) <= FIT_TOLERANCE_MM

        pairs = []
        if len(kept) == len(other):
            pairs = [(e, f) for e, f in zip(kept, reversed(other)) if matches(e, f)]
        elif partial:
            for path, peer in ((kept, other[::-1]), (kept[::-1], other)):
                for e, f in zip(path, peer):
                    if not matches(e, f) or any(e is x or f is y for x, y in pairs):
                        break
                    pairs.append((e, f))
        if not partial and len(pairs) != len(kept):
            return False
        for e, f in pairs:
            _pair_edges(self.pairs, self.vertices, e, f)
        return True

    def _mirror(self, kept):
        xy = self.shape.points
        for key in {i for e in kept for i in (e.start, e.end)}:
            if self.axis.sign(xy[key]) == 0:
                self.vertices[key] = key
        out = []
        for e in reversed(kept):  # Reverse the whole reflected path to preserve winding.
            uid = self.pairs.get(e.uid)
            if uid is None or uid == e.uid:
                uid = self.shape.new()
                self.pairs[e.uid] = uid
            ids = []
            for k in reversed(e.ids):
                peer = self.vertices.get(k)
                if peer is None:
                    peer = self.shape.new()
                    self.vertices[k] = peer
                if peer != k:
                    xy[peer] = self.axis.reflect(xy[k])
                ids.append(peer)
            out.append(Edge(uid, ids, e.types[::-1], self.old[uid].name if uid in self.old else "",
                            e.fold_angle, e.shortening))
        return out

    def rebuild(self, side):
        if side not in (-1, 1):
            raise GeometryRefused("Choose a side of the centerline")
        self.side = side
        shape, axis = self.shape, self.axis
        # Normalize junctions and keep smooth tangents perpendicular to the mirror line.
        for chain in shape.chains:
            for e in chain.edges:
                for slot, handle, kind in ((0, 1, e.types[0]), (-1, -2, e.types[1])):
                    uid = e.ids[slot]
                    if self.vertices.get(uid) == uid:
                        shape.points[uid][axis.normal] = axis.offset
                        if kind == "ALIGNED":
                            shape.points[e.ids[handle]][1-axis.normal] = shape.points[uid][1-axis.normal]

        result, separate, opposite = [], [], []
        for chain in shape.chains:  # A single crossing chain becomes one continuous line.
            kept, other, centered = self._partition(chain, side)
            if centered:
                result.append(chain)
                continue
            if not kept:
                opposite.append(replace(chain, edges=other))
                continue
            start, end = kept[0].start, kept[-1].end
            left = axis.sign(shape.points[start]) == 0
            right = axis.sign(shape.points[end]) == 0
            if not left and not right:
                separate.append(replace(chain, edges=kept))
                continue
            if chain.loop and not (left and right and start != end):
                raise GeometryRefused("Both sides must meet at two distinct junctions")
            if self.activation:
                self._pair_existing(kept, other, partial=True)
                # Splitting a cubic creates aligned handles after the initial
                # constraint pass. Both tangents must agree at a smooth join.
                for e, slot, tip, kind in ((kept[0], 1, start, kept[0].types[0]),
                                           (kept[-1], -2, end, kept[-1].types[1])):
                    if kind == "ALIGNED" and not axis.sign(shape.points[tip]):
                        shape.points[e.ids[slot]][1-axis.normal] = shape.points[tip][1-axis.normal]
            reflected = self._mirror(kept)
            joined = kept + reflected if right else reflected + kept
            if chain.loop:
                # Keep the old origin if it still exists, even when editing from the other side.
                origin = chain.edges[0].start
                i = next((j for j, e in enumerate(joined) if e.start == origin), 0)
                joined = joined[i:] + joined[:i]
            result.append(replace(chain, edges=joined))

        for chain in separate:  # Disjoint internal features are stored in adjacent pairs.
            peer_uid = self.lines.get(chain.uid)
            if self.activation:
                for candidate in opposite:
                    if ((candidate.loop, candidate.hole) == (chain.loop, chain.hole)
                            and self._pair_existing(chain.edges, candidate.edges)):
                        peer_uid = candidate.uid
                        opposite.remove(candidate)
                        break
            if peer_uid is None or peer_uid == chain.uid:
                peer_uid = shape.new()
            label = next((c.name for c in self.original.chains if c.uid == peer_uid), "")
            peer = replace(chain, uid=peer_uid, name=label, edges=self._mirror(chain.edges))
            result.extend((chain, peer))
        if not self.activation:
            # Keep existing line indices stable when the driving side changes.
            order = {c.uid: i for i, c in enumerate(self.original.chains)}
            result.sort(key=lambda c: order.get(c.uid, len(order)))
        shape.chains = result
        if not self.activation:
            # Compose an original split with reflection. A mirrored edge runs backwards.
            for uid, spans in list(self.remap.items()):
                other = self.pairs.get(uid)
                if other in self.old and other != uid:
                    self.remap[other] = [(1-hi, 1-lo, self.pairs[k]) for lo, hi, k in reversed(spans)
                                         if k in self.pairs]
        self.validate()
        return self

    def validate(self):
        shape = self.shape
        seen = set()
        for chain in shape.chains:
            if chain.loop and len(chain.edges) < 3:
                raise GeometryRefused("A closed boundary needs at least three edges")
            for i, edge in enumerate(chain.edges):  # Check continuity by identity.
                if edge.uid in seen or ((i or chain.loop) and chain.edges[i-1].end != edge.start):
                    raise GeometryRefused("Disconnected or duplicate symmetric edge")
                seen.add(edge.uid)
            poly = shape.poly(chain)
            if not np.isfinite(poly).all():
                raise GeometryRefused("The mirrored curve is not finite")
            if chain.loop:
                poly = poly[:-1]
                x, y = poly.T
                area = np.sum(x*np.roll(y,-1) - y*np.roll(x,-1)) * .5
                if abs(area) < MERGE_THRESHOLD_MM**2 or (not chain.uid and area < 0):
                    raise GeometryRefused("The retained half produces an invalid perimeter")
            if len(poly) > 2 and boundary_self_intersection(poly, chain.loop)[0]:
                raise GeometryRefused("The mirrored contour crosses itself")
        counterparts(shape, self.axis)

    def endpoint(self, uid, t, live):
        spans = self.remap.get(uid, [(0., 1., uid)])
        for lo, hi, target in spans:
            # A surviving edge shortened by a fillet retains the sewn interval
            # up to its new tip. Never extend this rule across a discarded split.
            trimmed = len(spans) == 1 and target == uid and not self.activation
            if target in live and hi > lo and (trimmed or lo-1.e-7 <= t <= hi+1.e-7):
                return target, float(np.clip((t-lo)/(hi-lo), 0, 1))
        return None

    def sewing_changes(self):
        """Read endpoint identities before the live RNA collections can move."""
        from .sewing import calc_sewing_span_edges
        live = self.shape.edges()
        updates, lost = [], []
        self.has_sewings = False
        for i, seam in enumerate(self.pattern.project.sewings):  # Each affected span once.
            for j, side in enumerate(seam.sides):
                if side.pattern is None or side.pattern.sketch != self.pattern.sketch:
                    continue
                self.has_sewings = True
                for k, span in enumerate(side.spans):
                    a = self.endpoint(span.line1_uuid, span.pos1, live)
                    b = self.endpoint(span.line2_uuid, span.pos2, live)
                    valid = a is not None and b is not None
                    if valid and a == b and span.line1_uuid == span.line2_uuid and span.pos1 != span.pos2:
                        valid = False
                    if valid and self.activation:
                        # Even a span with two retained ends can traverse a replaced arc.
                        try:
                            walk = calc_sewing_span_edges(span)
                        except (AttributeError, ValueError):
                            valid = False
                        else:
                            for n, edge in enumerate(walk):
                                lo = span.pos1 if n == 0 else float(span.reverse)
                                hi = span.pos2 if n == len(walk)-1 else float(not span.reverse)
                                lo, hi = sorted((lo, hi))
                                parts = self.remap.get(edge.global_uuid, [(0., 1., edge.global_uuid)])
                                if any(k not in live and min(hi, end) - max(lo, start) > 1.e-7
                                       for start, end, k in parts):
                                    valid = False
                                    break
                    if not valid:
                        lost.append((i, j, k))
                    elif a != (span.line1_uuid, span.pos1) or b != (span.line2_uuid, span.pos2):
                        updates.append((span, a, b))
        self.lost = lost
        return updates, lost

    def commit(self):
        """Publish the candidate once and let the existing mesh policy handle every reader."""
        pattern = self.pattern
        project, sketch = pattern.project, pattern.require_sketch()
        check_lock(pattern)
        updates, lost = self.sewing_changes()
        members = sketch.reading_patterns()
        _write(sketch, self.shape, self.original)
        sketch.symmetry_axis = self.axis.name
        sketch.symmetry_offset = self.axis.offset
        for member in members:  # Compensate the placement of this particular reader.
            if self.bake:
                member.rotation = (0. if member == pattern else
                                   member.rotation - (-1 if member.is_mirror else 1)*self.bake)
                member.grain_dir += self.bake
                if member.mesh_object is not None:
                    member.pending_basis_angle += self.bake
        for span, a, b in updates:  # Each RNA span owns two material positions.
            span.line1_uuid, span.pos1 = a
            span.line2_uuid, span.pos2 = b
        for i, j, k in reversed(lost):
            project.sewings[i].sides[j].spans.remove(k)
        sketch.geometry_written()
        for member in members:
            member.calc_bbox()
        if self.has_sewings:
            project.sewings_changed(members)
        project.clear_edge_finder()
        sketch.rebuild_meshes()
        return {"axis": self.axis.name, "offset": self.axis.offset, "side": self.side,
                "lost_spans": lost, "patterns": [member.name for member in members],
                "removed_rest_edges": [uid for uid in self.old.keys() - self.shape.edges().keys()
                                       if self.old[uid].fold_angle or self.old[uid].shortening]}


def _resize(collection, size):
    while len(collection) > size:
        collection.remove(len(collection)-1)
    while len(collection) < size:
        collection.add()


def _write(sketch, shape, original):
    """Retain the live vertex order, then append the candidate's genuinely new knots."""
    import bpy
    project = sketch.id_data
    edges = shape.edges()
    endpoints = dict.fromkeys(k for e in edges.values() for k in (e.start, e.end))
    keys = [v.global_uuid for v in sketch.vertices if v.global_uuid in endpoints]
    existing = set(keys)
    keys.extend(key for key in endpoints if key not in existing)
    index = {key:i for i, key in enumerate(keys)}
    selected = {entry.uuid for entries in (project.selected_vertices, project.selected_edges)
                for entry in entries}
    live = set(edges) | {k for e in edges.values() for k in e.ids} | {c.uid for c in shape.chains}
    gone = original.used - live
    project.forget_selected(gone)
    bpy.context.scene.qmyi.set_hover_object(None)
    for k in original.used:  # Retire wrappers before resizing an RNA collection.
        global_data.uuid2obj.pop(k, None)
    manager = global_data.temp_draw_manager
    if manager is not None:
        manager.hover_pick = None
        manager.pick_of_id.clear()
        manager.id_texture = None

    def bind(item, key):
        if item.global_uuid != key:
            item.global_idx = -1
            item.global_uuid = key
        global_data.uuid2obj[key] = item
        item.get_temp_data()
        item.is_selected = key in selected

    def point(v, key):
        bind(v, key)
        v.co = shape.points[key]
        v.proxy = None
        v.impacted = False

    _resize(sketch.vertices, len(keys))
    for v, key in zip(sketch.vertices, keys):  # One RNA vertex per pool entry.
        point(v, key)
    _resize(sketch.internal_lines, len(shape.chains)-1)
    for holder, chain in zip([sketch, *sketch.internal_lines], shape.chains):
        if holder != sketch:
            bind(holder, chain.uid)
            holder.name, holder.is_loop, holder.is_hole = chain.name, chain.loop, chain.hole
            holder.initialize()
        _resize(holder.edges, len(chain.edges))
        for e, data in zip(holder.edges, chain.edges):  # One RNA write per directed edge.
            bind(e, data.uid)
            e.name = data.name
            e.copy_rest(data)
            e.vertex_index = index[data.start], index[data.end]
            e.handle1_type, e.handle2_type = data.types
            _resize(e.handles, 2)
            _resize(e.spline_points, len(data.ids)-4)
            for v, k in zip([e.handles[0], *e.spline_points, e.handles[1]], data.ids[1:-1]):
                point(v, k)
            e.proxy = None
            e.need_update_points = True
            e.renderer = None
    for p in sketch.reading_patterns():  # Each member has different picks and placement.
        p.pick_ids.clear()


def mirrored_seam(seam):
    """Create a reflected sewing only on explicit request, keeping material direction."""
    project = seam.id_data
    runs = []
    for side in (seam.side1, seam.side2):
        p = side.pattern
        if not enabled(p) or not side.spans:
            raise GeometryRefused("Both sewing sides need a symmetric pattern and a valid span")
        shape = read(p.sketch)
        peers, _, _ = counterparts(shape, axis_of(p))
        out = []
        for span in side.spans:  # Each directed span maps independently.
            a, b = peers.get(span.line1_uuid), peers.get(span.line2_uuid)
            if a is None or b is None or a == span.line1_uuid or b == span.line2_uuid:
                raise GeometryRefused("A sewing endpoint has no distinct reflected edge")
            out.append((a, 1.-span.pos1, b, 1.-span.pos2, not span.reverse))
        runs.append(out)

    def signature(pattern, spans):
        return (pattern.global_uuid, tuple((a, round(t, 5), b, round(u, 5), r)
                                           for a, t, b, u, r in spans))

    wanted = [signature(p, run) for p, run in zip((seam.pattern1, seam.pattern2), runs)]
    for existing in project.sewings:  # Match either ordering, including a simultaneous reversal.
        current = [signature(s.pattern, [(v.line1_uuid, v.pos1, v.line2_uuid, v.pos2, v.reverse)
                                          for v in s.spans]) for s in existing.sides]
        reverse = [(p, tuple((b, u, a, t, not r) for a,t,b,u,r in reversed(spans)))
                   for p, spans in current]
        if wanted in (current, current[::-1], reverse, reverse[::-1]):
            raise GeometryRefused("The reflected seam already exists")
    rest = seam.fold_angle, seam.side1.shortening, seam.side2.shortening
    result = project.add_sewing_spans(*runs, pattern1=seam.pattern1, pattern2=seam.pattern2,
                                       color=tuple(seam.color))
    if result is None:
        raise GeometryRefused(project.last_sewing_error or "Cannot mirror this seam")
    result.fold_angle, result.side1.shortening, result.side2.shortening = rest
    return result
