"""Convert closed Blender curve splines to editable Qianyi panels."""
import bpy
import numpy as np
from bpy.types import Operator
from bpy.utils import register_classes_factory

from ..declarations import Operators
from ..model.qianyi_data import ensure_edit_mode
from ..model.qianyi_project import get_unique_name
from ..patternlib.curves import signed_area
from ..utilities.node_tree import get_active_node_tree


def _outline(spline, matrix):
    bezier = spline.type == 'BEZIER'
    controls = spline.bezier_points if bezier else spline.points
    transform = np.asarray(matrix, dtype=float)[:2]

    def xy(field, width=3):
        coords = np.empty((len(controls), width), dtype=np.float32)
        controls.foreach_get(field, coords.ravel())
        return (coords[:, :3] @ transform[:, :3].T + transform[:, 3])*1000.

    if len(controls) < 3:
        raise ValueError("Use at least three knots per closed spline")
    points = xy("co", 3 if bezier else 4)
    if bezier:
        incoming, outgoing = xy("handle_left"), xy("handle_right")
        # Mixed vector/free pairs still use Blender's actual cubic controls.
        curved = np.array([bp.handle_right_type != 'VECTOR' for bp in controls]) | np.roll(
            [bp.handle_left_type != 'VECTOR' for bp in controls], -1)
    else:
        if len(points) and np.allclose(points[0], points[-1], rtol=0, atol=1e-5):
            points = points[:-1]
        curved = np.zeros(len(points), dtype=bool)
    if len(points) < 3 or not np.isfinite(points).all():
        raise ValueError("A closed outline needs at least three distinct points in world XY")
    path = points
    if np.any(curved):
        curves = np.stack((points, outgoing, np.roll(incoming, -1, axis=0),
                           np.roll(points, -1, axis=0)), axis=1)
        t = np.linspace(0., 1., 64, endpoint=False)
        weights = np.stack(((1-t)**3, 3*(1-t)**2*t, 3*(1-t)*t**2, t**3), axis=1)
        path = (weights @ curves).reshape(-1, 2)
    area = signed_area(path)
    if not np.isfinite(area) or abs(area) < 1e-6:
        raise ValueError("No usable area in world XY")
    if area < 0:
        # Reverse the winding without changing the first knot or its tangent.
        order = (-np.arange(len(points))) % len(points)
        points = points[order]
        curved = curved[::-1]
        if bezier:
            incoming, outgoing = outgoing[order], incoming[order]
    edges = []
    for i, cubic in enumerate(curved):  # Each editor edge has its own keyed curve record.
        j = (i+1) % len(points)
        edge = dict(id=f"e{i}", ends=[i, j], kind="straight")
        if cubic:
            edge.update(kind="bezier", handles=[outgoing[i].tolist(), incoming[j].tolist()])
        edges.append(edge)
    return dict(id="outline", vertices=points.tolist(), edges=edges)


def curve_records(tree, objects, spacing):
    names = {p.name for p in tree.patterns}
    records, skipped = [], 0
    for obj in objects:  # Each selected object has a separate world transform.
        if obj.type != 'CURVE':
            continue
        for i, spline in enumerate(obj.data.splines):  # One independent panel per closed spline.
            if not spline.use_cyclic_u or spline.type not in {'POLY', 'BEZIER'}:
                skipped += 1
                continue
            try:
                outline = _outline(spline, obj.matrix_world)
                points = np.asarray(outline["vertices"])
                if np.min(np.linalg.norm(points-np.roll(points, 1, axis=0), axis=1)) < spacing*.02:
                    raise ValueError("Projected vertices are too close for this mesh spacing")
            except ValueError as exc:
                raise ValueError(f"{obj.name} [{i+1}]: {exc}") from exc
            name = get_unique_name(names, obj.name)
            names.add(name)
            records.append(dict(name=name, granularity_mm=spacing,
                                sketch=dict(id=name, outline=outline)))
    return records, skipped


class NODE_OT_convert_curve(Operator):
    """Project selected closed Bezier and Poly splines onto world XY, keeping the source objects"""
    bl_idname = Operators.ConvertCurve
    bl_label = "Selected Curves to Patterns"
    bl_options = {'REGISTER', 'UNDO'}

    granularity: bpy.props.FloatProperty(name="Mesh spacing (mm)", default=20., min=.5)

    @classmethod
    def poll(cls, context):
        if get_active_node_tree(context) is None or context.mode != 'OBJECT':
            return False
        if not any(o.type == 'CURVE' for o in context.selected_objects):
            cls.poll_message_set("Select a curve in the 3D Viewport first")
            return False
        return True

    def execute(self, context):
        from .. import qyapi
        tree = get_active_node_tree(context)
        try:
            qyapi.sim._require_idle()
            records, skipped = curve_records(tree, context.selected_objects, self.granularity)
            if not records:
                self.report({'WARNING'}, "Select closed Bezier or Poly splines in the 3D Viewport")
                return {'CANCELLED'}
            with qyapi.transaction("Convert curves to patterns", push=False):
                qyapi.patterns.create_many(records, project=tree.name)
        except (ValueError, RuntimeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        tree.set_active_pattern(tree.patterns[-1])
        ensure_edit_mode(context, "PATTERN")
        if context.area:
            context.area.tag_redraw()
        self.report({'INFO'}, f"Created {len(records)} pattern(s). Skipped {skipped} open or unsupported spline(s)")
        return {'FINISHED'}


register, unregister = register_classes_factory((NODE_OT_convert_curve,))
