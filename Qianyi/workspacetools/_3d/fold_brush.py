"""Toolbar controls for temporary normal forces during free simulation."""

from bpy.types import WorkSpaceTool

from ...declarations import Operators, WorkSpaceTools
from ..icons import tool_icon


class VIEW3D_T_qmyi_fold_brush(WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = WorkSpaceTools.FoldBrush.value
    bl_label = "Fold Brush"
    bl_description = "Paint a ridge or dent across closed seams during PDNewton free simulation. Hold Ctrl to invert"
    bl_operator = Operators.FoldBrush
    bl_icon = tool_icon(bl_idname)
    bl_cursor = 'CROSSHAIR'
    bl_keymap = tuple(
        (Operators.FoldBrush, {"type": "LEFTMOUSE", "value": "PRESS", "ctrl": ctrl}, None)
        for ctrl in (False, True)
    )

    @staticmethod
    def draw_settings(context, layout, tool):
        panel = context.scene.qmyi.solver
        layout.prop(panel, "brush_mode", expand=True)
        layout.prop(panel, "brush_radius_mm")
        layout.prop(panel, "brush_height_mm")
        layout.label(text="Ctrl to invert")

    @staticmethod
    def draw_cursor(context, tool, xy):
        from bpy_extras import view3d_utils
        from gpu_extras.presets import draw_circle_2d
        from mathutils import Vector
        region, view = context.region, context.region_data
        if not view or not region:
            return
        panel = context.scene.qmyi.solver
        # Estimate the footprint at the view pivot without casting rays in draw.
        offset = view.view_rotation @ Vector((panel.brush_radius_mm * .001, 0., 0.))
        project = view3d_utils.location_3d_to_region_2d
        a = project(region, view, view.view_location)
        b = project(region, view, view.view_location + offset)
        if a is None or b is None:
            return
        color = (.2, .95, 1., 1.) if panel.brush_mode == 'RAISE' else (1., .5, .16, 1.)
        draw_circle_2d(xy, color, max(3., (a-b).length), segments=48)
