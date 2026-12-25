"""Symmetry controls and previews for the pattern editor."""
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty
from bpy.utils import register_classes_factory

from ..utilities.canvas_zoom import canvas_point
from .. import global_data
from ..model import symmetry as sym
from ..model import symmetry_edits
from ..utilities.node_tree import get_active_node_tree
from ._2d_operator_base import Operator2DBase


def target(context):
    project = get_active_node_tree(context)
    if project is None:
        return None
    selected = project.get_selected_objects_by_mode("PATTERN", strict=False)
    if len(selected) == 1:
        return selected[0]
    return project.active_pattern


def preview(plans):
    """Build only transient view polylines. The draw handler consumes these verbatim."""
    manager = global_data.temp_draw_manager
    if manager is None:
        return
    lines = []
    source = []
    for plan in plans:  # Each instance places the same proposed curves independently.
        paths = [plan.shape.poly(c, 96) for c in plan.shape.chains]
        for p in plan.pattern.sketch_members():
            for path in paths:
                view = p.view_points(path @ sym.rotation(plan.bake))
                lines.append(np.ascontiguousarray(view, dtype=np.float32))
        if plan.activation:
            for edge in plan.shape.chains[0].edges:
                path = plan.shape.samples(edge, 96)
                if plan.axis.sign(path.mean(axis=0)) == plan.side:
                    view = plan.pattern.view_points(path @ sym.rotation(plan.bake))
                    source.append(np.ascontiguousarray(view, dtype=np.float32))
    manager.symmetry_preview = lines
    manager.symmetry_source = source


def clear(context):
    manager = global_data.temp_draw_manager
    if manager is not None:
        manager.symmetry_preview = []
        manager.symmetry_source = []
        manager.symmetry_axis = None
    if context.area:
        context.area.header_text_set(None)
        context.area.tag_redraw()


def insert(operator, pattern, edge, point, spline_index=None):
    from ._2d_operator_base import select_vertices
    try:
        plan, uid = symmetry_edits.on_edge(pattern, edge.global_uuid, np.asarray(point, float),
                                            spline=spline_index is not None, insert=spline_index)
        plan.commit()
    except sym.GeometryRefused as exc:
        operator.report({'WARNING'}, str(exc))
        return {'CANCELLED'}
    pattern.project.set_active_pattern(pattern)
    select_vertices(pattern.project, [global_data.get_obj_by_uuid(uid)])
    return {'FINISHED'}


def delete_or_merge(operator, context, project, patterns, selection, merge=False):
    from ..model.geometry import Edge2D
    from ..model.model_data import owner_pattern
    plans = []
    try:
        for pattern in patterns:  # Separate candidates keep a mixed selection atomic.
            if not sym.enabled(pattern):
                raise sym.GeometryRefused("Edit ordinary and symmetric patterns separately")
            keys = set()
            for item in selection:  # A selected edge includes its two endpoints.
                if owner_pattern(item).sketch_uuid == pattern.sketch_uuid:
                    if isinstance(item, Edge2D):
                        keys.update((item.vertex0.global_uuid, item.vertex1.global_uuid))
                    else:
                        keys.add(item.global_uuid)
            plans.append(symmetry_edits.remove_points(pattern, keys, merge=merge,
                                                       cursor=symmetry_edits.side_at_cursor(pattern)))
        for plan in plans:
            report = plan.commit()
            if report['removed_rest_edges']:
                operator.report({'WARNING'}, f"Removed rest settings on edges {report['removed_rest_edges']}")
            if report['lost_spans']:
                operator.report({'WARNING'}, f"Removed sewing spans: {report['lost_spans']}")
    except sym.GeometryRefused as exc:
        operator.report({'WARNING'}, str(exc))
        return {'CANCELLED'}
    project.clear_selected_objects_by_mode("EDGE")
    context.area.tag_redraw()
    return {'FINISHED'}


class NODE_OT_pattern_symmetry(Operator2DBase):
    """Apply the display rotation and keep the half under the pointer"""
    bl_idname = "qmyi.pattern_symmetry"
    bl_label = "Symmetric Edit"
    bl_options = {'UNDO', 'BLOCKING'}

    use_active_pattern: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    axis: EnumProperty(items=[('X', "X", "Horizontal, top and bottom"),
                              ('Y', "Y", "Vertical, left and right"),
                              ('OFF', "Off", "Keep the complete outline and stop reflecting edits")])

    def invoke(self, context, event):
        # Sidebar controls belong to the list row even if a different pattern is selected.
        self.pattern = get_active_node_tree(context).active_pattern if self.use_active_pattern else target(context)
        if self.pattern is None:
            self.report({'WARNING'}, "Select a pattern first")
            return {'CANCELLED'}
        if self.axis == 'OFF':
            if not sym.enabled(self.pattern):
                return {'CANCELLED'}
            try:
                sym.check_lock(self.pattern)
            except sym.GeometryRefused as exc:
                self.report({'WARNING'}, str(exc))
                return {'CANCELLED'}
            self.pattern.sketch.symmetry_axis = 'OFF'
            clear(context)
            return {'FINISHED'}
        try:
            self.base = sym.Plan(self.pattern, self.axis)
        except sym.GeometryRefused as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        self.canvas = next(r for r in context.area.regions if r.type == 'WINDOW')
        self.side = None
        self.plan = None
        self.reason = ""
        self.candidates = {}
        manager = global_data.temp_draw_manager
        manager.clear_tool_preview()
        shape = self.base.shape
        points = shape.poly(shape.chains[0])
        line = np.stack((points.min(0), points.max(0)))
        line[:, self.base.axis.normal] = self.base.axis.offset
        axis = self.pattern.view_points(line @ sym.rotation(self.base.bake))
        manager.symmetry_axis = np.ascontiguousarray(axis, dtype=np.float32)
        context.area.header_text_set("Move into the canvas to choose a half  |  Esc: cancel")
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def update_side(self, context, event):
        r = self.canvas
        x, y = event.mouse_x-r.x, event.mouse_y-r.y
        if not (0 <= x < r.width and 0 <= y < r.height):
            return False
        view = canvas_point(r, x, y)
        side = sym.cursor_side(self.pattern, self.base.axis, view, self.base.bake)
        if side == self.side:
            return self.plan is not None
        self.side, self.plan = side, None
        preview([])
        if side:
            if side not in self.candidates:
                try:
                    plan = sym.Plan(self.pattern, self.axis).rebuild(side)
                    plan.sewing_changes()
                    self.candidates[side] = plan
                except sym.GeometryRefused as exc:
                    self.candidates[side] = str(exc)
            result = self.candidates[side]
            if isinstance(result, str):
                self.reason = result
            else:
                self.plan = result
                preview([result])
                world = -side if self.axis == 'Y' and self.pattern.is_mirror else side
                label = (("Bottom", "Top") if self.axis == 'X' else ("Left", "Right"))[world > 0]
                lost = ", ".join(f"{i+1}/{j+1}/{k+1}" for i,j,k in result.lost)
                self.reason = f"Keep {label} (green dots)" + (f"  |  Remove seam/side/span {lost}" if lost else "")
        else:
            self.reason = "Move off the axis to choose a side"
        context.area.header_text_set(self.reason + "  |  Click: apply  |  Esc: cancel")
        context.area.tag_redraw()
        return self.plan is not None

    def modal(self, context, event):
        if event.type in {'RIGHTMOUSE', 'ESC'}:
            clear(context)
            return {'CANCELLED'}
        if event.type == 'MOUSEMOVE':
            self.update_side(context, event)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and self.update_side(context, event):
            try:
                result = self.plan.commit()
                if result["removed_rest_edges"]:
                    self.report({'WARNING'}, f"Removed rest settings on edges {result['removed_rest_edges']}")
                if self.plan.lost:
                    self.report({'WARNING'}, self.reason)
                return {'FINISHED'}
            except sym.GeometryRefused as exc:
                self.report({'WARNING'}, str(exc))
                return {'CANCELLED'}
            finally:
                clear(context)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        clear(context)


class NODE_OT_mirror_seam(Operator2DBase):
    """Create a reflected counterpart of one selected seam"""
    bl_idname = "qmyi.mirror_seam"
    bl_label = "Mirror Sewing"
    bl_options = {'UNDO'}

    def execute(self, context):
        project = get_active_node_tree(context)
        sides = project.get_selected_objects_by_mode("SEWING")
        seams = {side.sewing for side in sides if side.sewing is not None}
        if len(seams) != 1:
            self.report({'WARNING'}, "Select one sewing to mirror")
            return {'CANCELLED'}
        try:
            sym.mirrored_seam(seams.pop())
        except sym.GeometryRefused as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        context.area.tag_redraw()
        return {'FINISHED'}


register, unregister = register_classes_factory((NODE_OT_pattern_symmetry, NODE_OT_mirror_seam))
