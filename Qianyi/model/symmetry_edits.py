"""Single-sided editing operations shared by qyapi and the 2D tools."""
import math
from copy import copy, deepcopy
import numpy as np

from .symmetry import Axis, Chain, EPS, VECTOR, GeometryRefused, Plan, rotation, cursor_side
from .pattern_geometry import MERGE_THRESHOLD_MM, _arc_between
from ..utilities.curve_fit import cumulative_length


def side_at_cursor(pattern):
    from .. import global_data
    from ..utilities.coords_transform import region2view_coord
    import bpy
    manager = global_data.temp_draw_manager
    if not manager or not manager.mouse_location or not bpy.context.region:
        return 0
    member = manager.picked_pattern() or pattern.project.active_pattern
    if member is None or member.sketch_uuid != pattern.sketch_uuid:
        member = pattern
    axis = Axis(pattern.sketch.symmetry_axis, pattern.sketch.symmetry_offset)
    return cursor_side(member, axis, region2view_coord(bpy.context, manager.mouse_location))


def prepare_move(pattern, keys, driver):
    """Latch the selection on one side and keep the gesture's initial geometry."""
    plan = Plan(pattern)
    controls = {}
    for edge in plan.old.values():
        side = plan.edge_side(edge)
        controls.update((k, side) for k in edge.ids[1:-1])
    which = {k: controls[k] if k in controls else plan.axis.sign(plan.original.points[k])
             for k in keys}
    sides = set(which.values()) - {0}
    if len(sides) == 1:
        driver = sides.pop()
    if not driver and sides:
        raise GeometryRefused("Move the cursor to the side to edit")
    driver = driver or 1
    picked = {plan.vertices[k] if side == -driver else k for k, side in which.items()}
    return plan, picked, controls, driver


def move(pattern, keys, delta, driver):
    return move_candidate(prepare_move(pattern, keys, driver), delta)


def move_candidate(gesture, delta):
    initial, picked, controls, driver = gesture
    plan = copy(initial)
    plan.shape = deepcopy(initial.original)
    plan.pairs, plan.vertices = initial.pairs.copy(), initial.vertices.copy()
    plan.remap = {}
    old, xy = plan.original.points, plan.shape.points
    for key in picked:  # Each selected control contributes at most one displacement.
        xy[key] = old[key] + delta
        if plan.vertices[key] == key:
            xy[key][plan.axis.normal] = plan.axis.offset
        elif key not in controls and plan.axis.sign(xy[key]) != driver:
            raise GeometryRefused("A vertex cannot pass through its reflected partner")
    for e in plan.old.values():  # Transform the controls of each affected edge as a block.
        if not picked.intersection((e.start, e.end)):
            continue
        u = old[e.end] - old[e.start]
        v = xy[e.end] - xy[e.start]
        if min(np.linalg.norm(u), np.linalg.norm(v)) < EPS:
            raise GeometryRefused("This move collapses an edge")
        keys = [k for k in e.ids[1:-1] if k not in picked]
        if keys:
            frame = np.array([u, [-u[1], u[0]]])
            target = np.array([v, [-v[1], v[0]]])
            moved = (np.array([old[k] for k in keys])-old[e.start]) @ frame.T @ target / (u@u)
            xy.update(zip(keys, moved + xy[e.start]))
    return plan.rebuild(driver)


def curve(pattern, uid, form):
    plan = Plan(pattern)
    edge = plan.shape.edges()[uid]
    for key, point in zip((edge.ids[1], edge.ids[-2]), form['handles']):
        if point is not None:
            plan.shape.point(point, key)
    edge.types = tuple(form['handle_types'])
    if form["kind"] == "spline":
        if len(edge.ids)-4 != len(form["points"]):
            raise GeometryRefused("Unexpected spline topology")
        for k, point in zip(edge.ids[2:-2], form["points"]):
            plan.shape.point(point, k)
    return plan.rebuild(plan.edge_side(edge) or 1)


def on_edge(pattern, uid, point=None, *, spline=False, insert=None, remove=None,
            which=None, kind=None):
    plan = Plan(pattern)
    shape = plan.shape
    edge = shape.edges()[uid]
    side = plan.edge_side(edge) or 1
    selected = None
    if which is not None:
        index = 1 if which == 1 else -2
        selected = edge.ids[index]
        if point is not None:
            shape.point(point, selected)
        if kind is not None:
            types = list(edge.types)
            types[which-1] = kind
            edge.types = tuple(types)
    elif remove is not None:
        del edge.ids[2+remove]
    elif spline:
        selected = shape.point(point)
        edge.ids.insert(len(edge.ids)-2 if insert is None else 2+insert, selected)
    else:
        samples = shape.samples(edge)
        steps = np.diff(samples, axis=0)
        t = np.clip(((point-samples[:-1])*steps).sum(1) /
                    np.maximum(np.sum(steps**2, axis=1), 1.e-20), 0, 1)
        projected = samples[:-1] + t[:, None]*steps
        i = int(np.argmin(np.linalg.norm(projected-point, axis=1)))
        lengths = cumulative_length(samples)
        u = (lengths[i] + t[i]*(lengths[i+1]-lengths[i])) / lengths[-1]
        if min(u, 1-u)*lengths[-1] < MERGE_THRESHOLD_MM:
            raise GeometryRefused("The split is too close to an existing junction")
        at = point if edge.types == VECTOR and len(edge.ids) == 4 else None
        selected = plan.split(uid, [u], at=at)[0].end
    plan.rebuild(side)
    return plan, selected


def divide(pattern, plans):
    plan = Plan(pattern)
    cuts = {item["uuid"]: item for item in plans if item["cuts"]}
    side = plan.choose(cuts, side_at_cursor(pattern))
    made = []
    for uid in plan.normalize(cuts, side):  # Each selected pair is split once.
        item = cuts.get(uid, cuts.get(plan.pairs[uid]))
        fractions = np.array([cut for cut, _ in item['cuts']]) / item['table']['length']
        if uid != item['uuid']:
            fractions = 1 - fractions
        made.extend(p.uid for p in plan.split(uid, fractions))
    plan.rebuild(side)
    return plan, made


def remove_points(pattern, keys, *, merge=False, cursor=0):
    plan = Plan(pattern)
    shape = plan.shape
    side = plan.choose(keys, cursor)
    selected = plan.normalize(keys, side)
    remaining = []
    merged = False
    for chain in shape.chains:  # Splice each ordered run once, including open lines.
        starts = [e.start for e in chain.edges]
        ids = starts if chain.loop else starts + [chain.edges[-1].end]
        dropped = set(ids) & selected
        if plan.lines[chain.uid] == chain.uid and any(plan.vertices[k] == k for k in dropped) and (
                not chain.uid or any(plan.vertices[k] != k for k in ids)):
            raise GeometryRefused("Keep both center junctions or disable symmetry first")
        leaving = {}
        if merge and dropped:
            # Keep the first knot of each contiguous run at the run's center.
            if len(dropped) == len(ids):
                raise GeometryRefused("Cannot merge an entire chain")
            for i, key in enumerate(ids):
                if key not in dropped or ((i or chain.loop) and ids[i-1] in selected):
                    continue
                run = []
                for j in range(i, i+(len(ids) if chain.loop else len(ids)-i)):
                    k = ids[j % len(ids)]
                    if k not in selected:
                        break
                    run.append(k)
                dropped.remove(key)
                if len(run) > 1:
                    merged = True
                    center = np.mean([shape.points[k] for k in run], axis=0)
                    last = (i + len(run) - 1) % len(ids)
                    lost = [chain.edges[k % len(ids)] for k in range(i, i + len(run) - 1)]
                    adjacent = ([chain.edges[i-1]] if i or chain.loop else [])
                    if last < len(chain.edges):
                        adjacent.append(chain.edges[last])
                    if (any(e.fold_angle or e.shortening for e in lost)
                            and len({(e.fold_angle, e.shortening) for e in lost + adjacent}) > 1):
                        raise GeometryRefused("Resolve conflicting rest settings before merging")
                    if i or chain.loop:
                        shape.points[chain.edges[i-1].ids[-2]] += center - shape.points[key]
                    if last < len(chain.edges):
                        leaving[i] = chain.edges[last]
                        shape.points[leaving[i].ids[1]] += center - shape.points[run[-1]]
                    shape.points[key] = center
        kept = [i for i,k in enumerate(ids) if k not in dropped]
        if len(kept) < (3 if chain.loop else 2):
            if chain.uid:
                continue
            raise GeometryRefused("The outline would have fewer than three vertices")
        edges = []
        for i, j in zip(kept, kept[1:]+(kept[:1] if chain.loop else [])):
            # A deleted run leaves the incoming edge and the outgoing endpoint.
            edge = leaving.get(i, chain.edges[i])
            if not merge and (j - i) % len(ids) > 1:
                spliced = (chain.edges + chain.edges)[i:i + (j - i) % len(ids)]
                if len({(e.fold_angle, e.shortening) for e in spliced}) > 1:
                    raise GeometryRefused("Resolve conflicting rest settings before joining segments")
            edge.ids[0], edge.ids[-1] = ids[i], ids[j]
            controls = edge.ids[2:-2]
            if merge:
                run = []
                for k in [*controls, None]:
                    if k in selected:
                        run.append(k)
                        continue
                    if len(run) > 1:
                        merged = True
                        shape.points[run[0]] = np.mean([shape.points[v] for v in run], axis=0)
                        controls = [v for v in controls if v not in run[1:]]
                    run = []
                edge.ids[2:-2] = controls
            else:
                edge.ids[2:-2] = [k for k in controls if k not in selected]
                edge.types = tuple("VECTOR" if key in selected else kind for key, kind in
                                   zip((edge.ids[1], edge.ids[-2]), edge.types))
            edges.append(edge)
        chain.edges = edges
        remaining.append(chain)
    if merge and not merged:
        raise GeometryRefused("Select at least two adjacent points to merge")
    shape.chains = remaining
    return plan.rebuild(side)


def add_lines(pattern, chains, cursor=0):
    plan = Plan(pattern)
    shape = plan.shape
    drivers, made = [], []
    for segments, closed, hole in chains:  # One chain of authored segments per line.
        if not segments or (hole and not closed):
            raise GeometryRefused("A hole must have a closed boundary")
        first = a = shape.point(segments[0]['p0'])
        edges = []
        for i, seg in enumerate(segments):
            b = first if closed and i == len(segments)-1 else shape.point(seg['p1'])
            e = shape.straight(a,b)
            if 'samples' in seg:
                shape.fit(e, seg['samples'])
            else:
                e.types = seg['h1_type'], seg['h2_type']
                shape.point(seg['h1'], e.ids[1])
                shape.point(seg['h2'], e.ids[-2])
            edges.append(e)
            a = b
        chain = Chain(edges, shape.new(), closed, hole)
        shape.chains.append(chain)
        made.append([e.uid for e in edges])
        signs = plan.axis.distance(shape.poly(chain))
        far = signs[np.abs(signs) > EPS]
        if len(far):
            drivers.append(int(np.sign(far[0])))
            if np.min(far) < 0 < np.max(far) and not cursor:
                # An explicitly symmetric crossing is unambiguous without a cursor.
                pts = shape.poly(chain)
                if not np.allclose(pts, plan.axis.reflect(pts[::-1]), atol=.001, rtol=0):
                    raise GeometryRefused("Choose a driving side for a line crossing the center")
    if len(set(drivers)) > 1 and not cursor:
        raise GeometryRefused("Internal lines require a common driving side")
    side = drivers[0] if drivers else 1
    if cursor and len(chains) == 1 and len(far) and np.min(far) < 0 < np.max(far):
        side = cursor
    return plan.rebuild(side), made


def remove_line(pattern, index):
    plan = Plan(pattern)
    uid = plan.shape.chains[index+1].uid
    plan.shape.chains = [c for c in plan.shape.chains if c.uid not in (uid, plan.lines[uid])]
    return plan.rebuild(1)


def corner_indices(pattern, indices):
    plan = Plan(pattern)
    keys = [pattern.vertices[i].global_uuid for i in indices]
    side = plan.choose(keys, side_at_cursor(pattern))
    selected = plan.normalize(keys, side)
    if any(plan.vertices[k] == k for k in selected):
        raise GeometryRefused("A center junction must stay on the axis")
    return [i for i, v in enumerate(pattern.vertices) if v.global_uuid in selected]


def corner(pattern, indices, radius, mode, merge, check_crossing):
    from ..operators._2d_corner import plan_corner, plan_corner_merge
    order = corner_indices(pattern, indices)
    if merge and len(order) != 1:
        raise GeometryRefused("Select one corner to merge")
    data = (plan_corner_merge(pattern, order[0], radius=radius, mode=mode, check_crossing=check_crossing)
            if merge else plan_corner(pattern, order, radius=radius, mode=mode, check_crossing=check_crossing))
    plan, arcs = corner_candidate(pattern, data, mode)
    moved, lost = plan.sewing_changes()
    plan.commit()
    return dict(action="corner_vertices", mode=mode, pattern=pattern.name, radius=data["radius"],
                copies=len(pattern.sketch_members())-1, corners=arcs, warnings=[], sewings_moved=len(moved),
                lost_spans=lost, corner_uuids=[a["edge"] for a in arcs], merged=merge,
                smallest_radius=data.get('smallest_radius', 0.), largest_radius=data.get('largest_radius', radius))


def corner_candidate(pattern, data, mode):
    from ..operators._2d_corner import _corner_piece
    plan = Plan(pattern)
    side = plan.choose([pattern.vertices[t["index"]].global_uuid for t in data["entries"]])
    shape = plan.shape
    edges = shape.edges()
    consumed, arcs = set(), []
    for entry in data["entries"]:  # Each corner joins the retained ends of its neighbours.
        prev, nxt = edges[entry["prev_uuid"]], edges[entry["next_uuid"]]
        a = prev.start if entry.get("consume_prev") else prev.end
        b = nxt.end if entry.get("consume_next") else shape.point(entry["tangent2"])
        if not entry.get("consume_prev"):
            shape.point(entry["tangent1"], a)
        nxt.ids[0] = b
        curve = shape.straight(a,b)
        if mode != "CHAMFER":
            curve.types = ("FREE","FREE")
            shape.point(entry["arc"]["handle1"], curve.ids[1])
            shape.point(entry["arc"]["handle2"], curve.ids[-2])
        for label, edge in (("prev",prev),("next",nxt)):
            if entry.get("consume_"+label):
                consumed.add(edge.uid)
                plan.record(edge.uid, [(0.,1.,curve.uid)])
        holder = shape.chains[0 if entry["line_index"] is None else entry["line_index"]+1]
        i = holder.edges.index(prev)
        holder.edges.insert(i+1,curve)
        arcs.append({"index":entry["index"],"tangent_mm":entry["tangent"],"edge":curve.uid})
    for chain in shape.chains:
        chain.edges = [e for e in chain.edges if e.uid not in consumed]
    for uid, trim in data['trims'].items():  # One arc-length map per trimmed edge.
        if uid not in consumed:
            e = edges[uid]
            shape.fit(e, _corner_piece(trim))
            plan.record(uid, [(trim['start']/trim['length'], 1-trim['end']/trim['length'],uid)])
    return plan.rebuild(side), arcs


def fan_candidate(pattern, data):
    plan = Plan(pattern)
    pivot, target = data['pivot'], data['target']
    side = plan.axis.sign(target['point']) or plan.axis.sign(pivot['point'])
    if not side or plan.axis.sign(pivot['point']) == -side:
        raise GeometryRefused("Keep the fan radius in one half of the pattern")
    splits = {}
    for loc in (pivot, target):  # Split the two radial landmarks once.
        if min(loc['arc'], loc['length'] - loc['arc']) >= MERGE_THRESHOLD_MM:
            splits.setdefault(loc['edge_uuid'], []).append(loc['arc'] / loc['length'])
    knots = {}
    for uid, cuts in splits.items():
        pieces = plan.split(uid, cuts)
        knots[uid] = dict(zip(sorted(cuts), (edge.end for edge in pieces)))

    def landmark(loc):
        edge = plan.old[loc['edge_uuid']]
        if loc['arc'] < MERGE_THRESHOLD_MM:
            return edge.start
        if loc['length'] - loc['arc'] < MERGE_THRESHOLD_MM:
            return edge.end
        return knots[edge.uid][loc['arc'] / loc['length']]

    a, b = landmark(pivot), landmark(target)
    shape, edges = plan.shape, plan.shape.chains[0].edges
    if not plan.axis.sign(shape.points[b]):
        raise GeometryRefused("The moving end of a fan cannot be a center junction")
    i = next(i for i,e in enumerate(edges) if e.start == a)
    edges = edges[i:] + edges[:i]
    j = next(i for i,e in enumerate(edges) if e.start == b)
    # Keep the chain containing the opposite half stationary. Rotating the
    # complementary path in the opposite direction opens the same sector.
    forward = all(plan.axis.sign(shape.points[e.start]) != -side for e in edges[:j])
    turn = edges[:j] if forward else edges[j:]
    if any(plan.axis.sign(shape.points[e.start]) == -side for e in turn):
        raise GeometryRefused("The fan would move both halves through the centerline")
    angle = -data['angle'] if forward == data['rotates_forward'] else data['angle']
    new = shape.point(shape.points[b])
    turn[-1 if forward else 0].ids[-1 if forward else 0] = new
    selected = {key for e in turn for key in e.ids} - {a}
    center = shape.points[a]
    keys = list(selected)
    shape.points.update(zip(keys,(np.array([shape.points[k] for k in keys])-center)
                            @ rotation(angle).T + center))
    arc = shape.straight(new,b) if forward else shape.straight(b,new)
    curve = _arc_between(shape.points[arc.start],shape.points[arc.end],center,data["radius"])
    arc.types = ("FREE","FREE")
    shape.point(curve["handle1"],arc.ids[1])
    shape.point(curve["handle2"],arc.ids[-2])
    edges.insert(j, arc)
    shape.chains[0].edges = edges
    return plan.rebuild(side), arc, turn


def fan(pattern, data):
    from ..operators._2d_fan import _sewings_on
    plan, arc, turn = fan_candidate(pattern, data)
    moved = len(plan.sewing_changes()[0])
    plan.commit()
    rotated = [e.uid for e in turn]
    followed = _sewings_on(pattern, rotated + [plan.pairs[k] for k in rotated])
    return dict(action="pivot_fan",pattern=pattern.name, angle_deg=math.degrees(data['angle']),
                radius_mm=data['radius'], added_area_mm2=2*data['added_area'],
                copies=len(pattern.sketch_members())-1, warnings=[], sewings_moved=moved,
                sewings_followed=followed, arc_uuids=[arc.uid], rotated_edges=rotated)


def intersections(pattern, jobs):
    candidate = Plan(pattern)
    by_edge = {}
    for line, chain, places in jobs:  # Convert each crossing to a directed arc fraction.
        for arc, _ in places:
            i, local = chain.place(arc)
            edge = line.edges[i]
            length = float(cumulative_length(chain.points[i])[-1])
            if min(local, length-local) >= MERGE_THRESHOLD_MM:
                by_edge.setdefault(edge.global_uuid, []).append(local/length)
    if not by_edge:
        raise GeometryRefused("The intersections already have vertices")
    side = candidate.choose(by_edge, side_at_cursor(pattern) or 1)
    inserted = set()
    for key in candidate.normalize(by_edge, side):  # Only one of each mirrored pair.
        cuts = by_edge[key] if key in by_edge else 1-np.asarray(by_edge[candidate.pairs[key]])
        inserted.update(e.end for e in candidate.split(key, cuts)[:-1])
    candidate.rebuild(side).commit()
    points = [v for v in pattern.vertices if v.global_uuid in inserted]
    return dict(pattern=pattern.name, points=points, snapped=0, warnings=[])


def fit(pattern, line, first, last, kept, last_piece, mode, moved):
    candidate = Plan(pattern)
    shape = candidate.shape
    chain = next(c for c in shape.chains if c.uid == line.global_uuid)
    side = candidate.edge_side(chain.edges[first]) or 1
    count = len(chain.edges)
    chain.edges = chain.edges[first:last+1]
    for edge, points in ((chain.edges[0],kept), (chain.edges[-1],last_piece)):
        if points is None:
            continue
        shape.point(points[0],edge.start)
        shape.point(points[-1],edge.end)
        shape.fit(edge,points)
    candidate.rebuild(side)
    updates, lost = candidate.sewing_changes()
    candidate.commit()
    return dict(pattern=pattern.name, mode=mode, moved=moved, dropped_pieces=count-len(chain.edges),
                dropped_sewings=0, removed_spans=[str(v) for v in lost], sewings_moved=len(updates),
                edges=[e.uid for e in chain.edges])
