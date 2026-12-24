"""Exercise the Create Pattern menu in a disposable factory-startup Blender UI."""
from pathlib import Path
import os
import sys
import traceback

import bpy
import numpy as np

if os.environ.get("QY_GC_UI_LOG"):
    sys.stdout = sys.stderr = open(os.environ["QY_GC_UI_LOG"], "w", buffering=1)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
import Qianyi
from Qianyi import qyapi
from Qianyi.operators.ConvertCurveOperator import curve_records


def exercise():
    qyapi.projects.create("Drawing")
    t = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
    win = bpy.context.window_manager.windows[0]
    area = max(win.screen.areas, key=lambda a: a.width*a.height)
    area.type = "NODE_EDITOR"
    area.ui_type = t.bl_idname
    area.spaces.active.node_tree = t
    data = bpy.data.curves.new("Drawing", "CURVE")
    obj = bpy.data.objects.new("Outline", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (.12, -.18, .4)
    obj.scale = (1.5, 2., 1.)
    for item in bpy.context.view_layer.objects:  # RNA selection is per object.
        item.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    data.splines.new("POLY")
    poly = data.splines.new("POLY")
    poly.use_cyclic_u = True
    poly.points.add(3)
    poly.points.foreach_set("co", np.array([[0,0,0,1],[0,.1,0,1],[.2,.1,0,1],[.2,0,0,1]], "f").ravel())
    curve = data.splines.new("BEZIER")
    curve.use_cyclic_u = True
    curve.bezier_points.add(3)
    for bp, co in zip(curve.bezier_points, ((.4,0,0),(.4,.1,0),(.6,.1,0),(.6,0,0))):
        bp.co = co
        bp.handle_left_type = bp.handle_right_type = "VECTOR"
    curve.bezier_points[1].handle_right_type = "FREE"
    curve.bezier_points[1].handle_right = (.43, .16, 0.)
    curve.bezier_points[2].handle_left_type = "FREE"
    curve.bezier_points[2].handle_left = (.52, .14, 0.)
    bpy.context.view_layer.update()
    yield .3
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=win, area=area, region=region):
        for tool in ("qmyi.add_poly", "qmyi.pattern_pen", "qmyi.select"):
            assert bpy.ops.wm.tool_set_by_id(name=tool) == {'FINISHED'}
        assert bpy.ops.node.qmyi_convert_curve.poll()
        records, skipped = curve_records(t, [obj], 10.)
        assert len(records) == 2 and skipped == 1
        bpy.ops.ed.undo_push(message="Drawing")
        assert bpy.ops.node.qmyi_convert_curve("EXEC_DEFAULT", True, granularity=10.) == {"FINISHED"}
    yield .3
    assert len(t.patterns) == 2
    for p in t.patterns:  # Inspect both actual meshes.
        assert p.mesh_object is not None and not p.is_invalid and p.calc_area() > 0
        assert p.granularity == 10.
    np.testing.assert_allclose(np.ptp([v.co[:] for v in t.patterns[0].vertices], axis=0), [300,200], atol=.001)
    e = t.patterns[1].edges[2]
    np.testing.assert_allclose(e.handle1.co, (900,100), atol=.001)
    np.testing.assert_allclose(e.handle2.co, (765,140), atol=.001)
    assert obj.type == 'CURVE' and len(data.splines) == 3
    again, _ = curve_records(t, [obj], 10.)
    assert [r["name"] for r in again] == ["Outline.002", "Outline.003"]
    # A bad second spline must reject the batch without changing prior panels.
    points = again[1]["sketch"]["outline"]["vertices"]
    again[1]["sketch"]["outline"]["edges"] = [
        dict(id=f"e{i}", ends=[i, (i+1)%4]) for i in range(4)]
    points[:] = [[0,0], [100,100], [0,100], [100,0]]
    try:
        qyapi.patterns.create_many(again, project=t.name)
    except qyapi.QyapiError:
        pass
    else:
        raise AssertionError("Invalid outline accepted")
    assert len(t.patterns) == 2
    with bpy.context.temp_override(window=win):
        assert bpy.ops.ed.undo() == {"FINISHED"}
    yield .3
    assert not qyapi.patterns.list()["patterns"]
    assert len(bpy.data.objects["Outline"].data.splines) == 3
    print("CURVE PASS")


steps = exercise()


def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


assert not bpy.app.background and not bpy.data.filepath
Qianyi.register()
bpy.app.timers.register(tick, first_interval=.5)
