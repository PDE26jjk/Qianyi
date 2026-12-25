"""Transient pattern-editor dimensions. All anchors are in the same millimetres as the sketch."""

import math
from itertools import islice

import blf
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix

from .. import global_data
from ..utilities.canvas_zoom import canvas_point, screen_point
from ..model.geometry import Edge2D, Vertex2D
from ..model.model_data import owner_pattern
from ..model.sewing import SewingOneSide
from ..model.sewing_geometry import run_place, side_runs
from ..preferences import PACKAGE_NAME
from ..render_core.measurements import place, polyline, seam_text
from ..utilities.node_tree import get_active_node_tree


def preferences(context):
    addons = getattr(getattr(context, "preferences", None), "addons", {})
    return getattr(addons.get(PACKAGE_NAME), 'preferences', None)


def _digits(context):
    return getattr(preferences(context), 'measurement_precision', 1)


def mm(value, digits):
    return f"{value:.{digits}f} mm"


def segment(points, digits, prefix=""):
    sample = polyline(points)
    if sample is not None:
        length, mid, normal = sample
        return mid, normal, prefix + mm(length, digits)


def show(context, labels):
    manager = global_data.temp_draw_manager
    area = getattr(context, "area", None)
    if manager is not None and area and hasattr(area, "as_pointer"):
        manager.dimensions = (area.as_pointer(), tuple(item for item in labels if item))


def clear():
    if global_data.temp_draw_manager is not None:
        global_data.temp_draw_manager.dimensions = None


def move(context, point, delta, curves=(), member=None):
    if not getattr(preferences(context), 'show_measurements', True):
        return
    x, y = delta
    d = _digits(context)
    items = [(point, (0, 1), f"ΔX {x:+.{d}f}   ΔY {y:+.{d}f}   ↗ {mm(math.hypot(x, y), d)}")]
    # Only measure the immediate neighbourhood. A whole-pattern drag can
    # carry thousands of curves with no change in their length.
    if len(curves) <= 8:
        for curve in curves:
            edge = curve.edge
            if edge is None:
                continue
            reader = member if member and member.sketch == edge.sketch else owner_pattern(edge)
            if reader:
                items.append(segment(reader.view_points(curve.render_points), d))
    show(context, items)


def rectangle(context, rect):
    d = _digits(context)
    show(context, [segment([line.p1, line.p2], d) for line in (rect.l1, rect.l2)])


def pen(context, curves):
    if not getattr(preferences(context), 'show_measurements', True):
        return
    d = _digits(context)
    items = [polyline(c.render_points) for c in curves]
    items = [item for item in items if item]
    if items:
        length, mid, normal = items[-1]
        total = sum(item[0] for item in items)
        text = mm(length, d) + (f"   Σ {mm(total, d)}" if len(items) > 1 else "")
        show(context, [(mid, normal, text)])
    else:
        clear()


def seam(context, anchor, a, b=None):
    d = _digits(context)
    text = "A " + mm(abs(a), d) if b is None else seam_text(a, b, d)
    show(context, [(anchor, (0, 1), text)])


def side_length(side):
    return sum(abs(run[3]) for run in side_runs(side))


def _member(project, item):
    active = project.active_pattern
    return active if active and active.sketch == item.sketch else owner_pattern(item)


def selection(project, mode, digits):
    selected = project.get_selected_objects_by_mode(mode, strict=False)
    if not selected:
        return
    if mode == 'SEWING':
        seen = set()
        for side in selected:
            if not isinstance(side, SewingOneSide) or not side.sewing:
                continue
            sewing = side.sewing
            if sewing.global_uuid in seen or len(sewing.sides) != 2:
                continue
            seen.add(sewing.global_uuid)
            a, b = sewing.sides
            if not a.pattern or not b.pattern or not side.spans:
                continue
            runs = side_runs(side)
            if runs:
                _, run, start, travel = max(runs, key=lambda item: abs(item[3]))
                _, _, pt = run_place(run, start + .5 * travel)
                yield side.pattern.pattern_to_view_pos(pt), (0, 1), seam_text(
                    side_length(a), side_length(b), digits)
        return
    if mode == 'PATTERN':
        for pattern in selected:
            lo, hi = pattern.get_bbox()
            mid = pattern.pattern_to_view_pos(pattern.center)
            yield mid, (0, 1), f"{hi[0]-lo[0]:.{digits}f} × {mm(hi[1]-lo[1], digits)}"
        return
    vertices = [v for v in selected if isinstance(v, Vertex2D)]
    if len(vertices) == 2:
        coords = [_member(project, v).pattern_to_view_pos(v.co) for v in vertices]
        yield segment(coords, digits)
    edges = [e for e in selected if isinstance(e, Edge2D)]
    if len(edges) > 1:
        lengths = [edge.length for edge in edges]
        if None not in lengths:
            yield None, (0, 1), f"Σ {mm(sum(lengths), digits)}"
    for edge in edges:
        member = _member(project, edge)
        if member and edge.render_points is not None and edge.length is not None:
            sample = polyline(member.view_points(edge.render_points))
            if sample:
                _, anchor, normal = sample
                x, y = member.pattern_to_view_pos(member.center)
                if (anchor[0]-x)*normal[0] + (anchor[1]-y)*normal[1] < 0:
                    normal = (-normal[0], -normal[1])
                yield anchor, normal, mm(edge.length, digits), edge.length


def _labels(context, tree, manager, digits):
    if manager.dimensions and manager.dimensions[0] == context.area.as_pointer():
        return manager.dimensions[1]
    mode = context.scene.qmyi.edit_mode
    if (mode == 'SEWING' and tree.selected_sewing_edge1 is not None
            and context.scene.qmyi.edit_sub_mode == 'ADD_SEWING1'):
        edge = tree.selected_sewing_edge1
        hover = context.scene.qmyi.hover_object
        if edge.length is not None and manager.mouse_location is not None:
            distinct = hover != edge or manager.picked_pattern() != tree.selected_sewing_pattern1
            other = hover.length if isinstance(hover, Edge2D) and distinct else None
            text = seam_text(edge.length, other, digits) if other is not None else mm(edge.length, digits)
            return [(canvas_point(context.region, *manager.mouse_location), (0, 1), text)]
    if not (tree.selected_edges or tree.selected_vertices or tree.selected_sewings or tree.selected_patterns):
        return ()
    # Reuse numeric anchors while panning. The render snapshot tracks transforms and topology.
    plan = manager.last_render_plan
    key = (tree.as_pointer(), mode, digits, tree.active_pattern_index)
    cached = manager.dimension_cache
    if manager.use_batched_renderer and plan and cached and cached[0] is plan and cached[1] == key:
        return cached[2]
    # Keep the aggregate over the entire selection, but limit per-edge text work.
    labels = list(islice(selection(tree, mode, digits), 64))
    manager.dimension_cache = (plan, key, labels)
    return labels


def draw(context):
    tree = get_active_node_tree(context)
    manager = global_data.temp_draw_manager
    if tree is None or manager is None:
        return
    prefs = preferences(context)
    if not getattr(prefs, 'show_measurements', True):
        return
    try:
        labels = _labels(context, tree, manager, _digits(context))
    except (ReferenceError, ValueError, AttributeError, IndexError):
        # Stale or incomplete selections are retired on the next editor refresh.
        return
    if not labels:
        return
    region = context.region
    scale = context.preferences.system.ui_scale
    size = round(getattr(prefs, 'measurement_font_size', 12) * scale)
    blf.size(0, size)
    occupied, placed, corners = [], [], []
    units_per_pixel = abs(canvas_point(region, 1, 0)[0] - canvas_point(region, 0, 0)[0])
    multiple = len(labels) > 1 and any(item and item[0] is None for item in labels)
    if manager.mouse_location is not None:
        x, y = manager.mouse_location
        occupied.append((x - 8, y - 8, x + 12, y + 12))
    for item in labels:
        if not item:
            continue
        point, normal, text = item[:3]
        pos = (region.width/2, region.height-2*size) if point is None else screen_point(
            region, *point, clip=False)
        w, _ = blf.dimensions(0, text)
        # Preserve the total instead of letting short edges cover a zoomed-out pattern.
        if multiple and len(item) == 4 and item[3] < (w + 8) * units_per_pixel:
            continue
        rect = place(pos, normal, (math.ceil(w) + 12, size + 10), (region.width, region.height), occupied)
        if rect:
            l, b, r, t = rect
            placed.append((l + 6, b + 6, text))
            corners.extend(((l, b), (r, b), (r, t), (l, b), (r, t), (l, t)))
    if not placed:
        return
    # Allocate the ID offscreen only after drawing labels. Its first allocation
    # restores the default framebuffer, which can lose a POST_PIXEL overlay.
    with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
        gpu.matrix.load_identity()
        gpu.matrix.load_projection_matrix(Matrix((
            (2 / region.width, 0, 0, -1), (0, 2 / region.height, 0, -1),
            (0, 0, 1, 0), (0, 0, 0, 1))))
        _paint(corners, placed)


def _paint(corners, placed):
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    old = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        shader.bind()
        shader.uniform_float('color', (.025, .038, .052, .87))
        batch_for_shader(shader, 'TRIS', {"pos": corners}).draw(shader)
        blf.color(0, .9, 1., .98, 1.)
        for x, y, text in placed:
            blf.position(0, x, y, 0)
            blf.draw(0, text)
    finally:
        gpu.state.blend_set(old)
