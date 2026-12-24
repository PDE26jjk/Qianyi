"""Use Blender with Qianyi enabled and an empty startup scene. No external scene needed."""

from types import SimpleNamespace

import bpy
import numpy as np

from Qianyi import global_data, qyapi
from Qianyi.gizmos import measurements as labels
from Qianyi.model import sewing_geometry
from Qianyi.operators._2d_add_sewing_free import set_preview
from Qianyi.operators._2d_corner import NODE_OT_corner, plan_corner
from Qianyi.operators._2d_fan import NODE_OT_fan
from Qianyi.operators._2d_add_sewing_m2n import NODE_OT_add_sewing_m2n
from Qianyi.operators._2d_sewing_edit import NODE_OT_sewing_edit


def verify(context):
    qyapi.projects.create("Dimensions")
    for name, width in (("front", 120), ("back", 100)):
        qyapi.patterns.create([[0, 0], [width, 0], [width, 90], [0, 90]], name=name)
    qyapi.data.mesh.rebuild()
    tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
    a, b = tree.patterns
    b.anchor = (165, 0)
    tree.add_sewing(a.edges[0], 0., a.edges[0], 1., False, b.edges[0], 0., b.edges[0], 1., False)
    tree.selected_edges.clear()
    tree.selected_vertices.clear()
    for e in a.edges[:2]:
        tree.selected_edges.add().uuid = e.global_uuid
    items = list(labels.selection(tree, "EDGE", 1))
    assert [x[2] for x in items] == ["Σ 210.0 mm", "120.0 mm", "90.0 mm"], items
    tree.selected_edges.clear()
    for point in [a.vertices[0], a.vertices[2]]:
        tree.selected_vertices.add().uuid = point.global_uuid
    assert next(labels.selection(tree, "EDGE", 1))[2] == "150.0 mm"
    tree.selected_vertices.clear()
    tree.selected_sewings.clear()
    for side in tree.sewings[0].sides:
        tree.selected_sewings.add().uuid = side.global_uuid
    items = list(labels.selection(tree, "SEWING", 1))
    assert len(items) == 1 and items[0][2].endswith("Δ -20.0 mm   B/A 0.833"), items
    print("DIMENSION_SELECTION", items, flush=True)
    mgr = global_data.temp_draw_manager
    fake = SimpleNamespace(area=SimpleNamespace(as_pointer=lambda: 123, tag_redraw=lambda: None),
                           preferences=context.preferences,
                           region=SimpleNamespace(view2d=SimpleNamespace(region_to_view=lambda x, y: (x, y))))
    rect = mgr.add_Rect()
    rect.set_p1((120., 90.))
    rect.set_p2((0., 0.))
    labels.rectangle(fake, rect)
    assert len(mgr.dimensions[1]) == 2
    mgr.clear()
    assert mgr.dimensions is None
    labels.move(fake, (0, 0), (3, -4),
                [SimpleNamespace(edge=a.edges[0], render_points=[(0, 0), (0, 6)])], a)
    assert "5.0 mm" in mgr.dimensions[1][0][2]
    assert mgr.dimensions[1][1][2] == "6.0 mm"
    labels.pen(fake, [SimpleNamespace(render_points=e.render_points) for e in a.edges[:2]])
    assert "210.0 mm" in mgr.dimensions[1][0][2]
    set_preview(fake, tree, b, b.sketch, 0., b.vertices[0].co, 80.,
                dict(pattern=a.global_uuid, run=sewing_geometry.run_key(a), start=0, travel=-100))
    assert "B/A 0.800" in mgr.dimensions[1][0][2]
    op = SimpleNamespace(held=dict(which=2, patterns=[a.global_uuid, b.global_uuid],
                                   runs=[[dict(travel=-30), dict(travel=70)], []]),
                         pointer=(10, 10), travel=75., project=lambda _: tree,
                         pattern=b, run=b.sketch, start_distance=0., start_point=b.vertices[0].co)
    NODE_OT_add_sewing_m2n.refresh(op, fake)
    assert "B/A 0.750" in mgr.dimensions[1][0][2]
    op = SimpleNamespace(drag_places=lambda _: (0., 60.), project=tree, pattern=b, run=b.sketch,
                         snapped_mark=None, other=tree.sewings[0].side1, pointer_region=(0, 0),
                         runs=sewing_geometry.side_runs(tree.sewings[0].side2), travel=100.)
    NODE_OT_sewing_edit.refresh(op, fake)
    assert "B/A 0.500" in mgr.dimensions[1][0][2], mgr.dimensions
    op = SimpleNamespace(pattern=lambda _: a, pointer_angle=lambda *_: np.pi / 6,
                         pivot_location=(60, 0), target_location=(60, 90))
    NODE_OT_fan.refresh(op, fake, None)
    assert not op.blocked and "46.6 mm" in mgr.dimensions[1][0][2], mgr.dimensions
    op = SimpleNamespace(pattern=a, mode="ROUND", set_status=lambda *_: None)
    NODE_OT_corner.draw_preview(op, fake, plan_corner(a, [0], radius=10.))
    assert "R 10.0" in mgr.dimensions[1][0][2]
    print("DIMENSION_CORNER", mgr.dimensions[1], flush=True)
    mgr.clear_tool_preview()
    assert mgr.dimensions is None
    tree.active_pattern_index = 0
    tree.selected_patterns.clear()
    tree.selected_patterns.add().uuid = a.global_uuid
    assert next(labels.selection(tree, "PATTERN", 1))[2] == "120.0 × 90.0 mm"
    tree.selected_patterns.clear()
    tree.selected_sewings.clear()
    for e in a.edges:
        tree.selected_edges.add().uuid = e.global_uuid
    a.rotation = .38
    items = list(labels.selection(tree, "EDGE", 1))
    np.testing.assert_allclose(items[1][0], a.pattern_to_view_pos((60, 0)), atol=.001)
    print("DIMENSION_PASS", flush=True)
    return tree


if __name__ == "__main__":
    prefs = bpy.context.preferences.addons['Qianyi'].preferences
    saved = prefs.measurement_precision
    try:
        prefs.measurement_precision = 1
        verify(bpy.context)
    finally:
        prefs.measurement_precision = saved
