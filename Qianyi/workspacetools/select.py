import bpy
from bpy.types import WorkSpaceTool

from ..utilities.console import console
from ..keymaps import tool_select
from ..declarations import GizmoGroups, Operators, WorkSpaceTools
from .icons import tool_icon


class NODE_T_qmyi_select(WorkSpaceTool):
    bl_space_type = "NODE_EDITOR"
    bl_context_mode = None
    bl_idname = WorkSpaceTools.Select.value
    bl_label = "Select"
    bl_description = "Click to select or drag a box around pattern pieces, points, edges or seams"
    bl_icon = tool_icon(bl_idname)
    bl_widget = GizmoGroups.Preselection
    bl_keymap = (*tool_select,)

    def draw_settings(context, layout, tool):
        props = tool.operator_properties(Operators.Select)
        layout.prop(props, "mode", text="", expand=True, icon_only=True)

    def draw_cursor(context, tool, xy):
        if context.scene.qmyi.edit_sub_mode != "EDGE_VERTEX":
            context.scene.qmyi.edit_sub_mode = "EDGE_VERTEX"
            console.debug('edit_sub_mode = EDGE_VERTEX')
            context.area.tag_redraw()