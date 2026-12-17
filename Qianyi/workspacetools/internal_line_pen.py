import bpy
from bpy.types import WorkSpaceTool

from ..keymaps import tool_generic
from ..declarations import GizmoGroups, Operators, WorkSpaceTools
from ..model.qianyi_data import ensure_edit_mode
from .icons import tool_icon


class NODE_T_qmyi_internal_line_pen(WorkSpaceTool):
    bl_space_type = "NODE_EDITOR"
    bl_context_mode = None
    bl_idname = WorkSpaceTools.InternalLinePen.value
    bl_label = "Internal Line Pen"
    bl_description = "Draw an internal line on a pattern and press Enter to finish it"
    bl_icon = tool_icon(bl_idname)
    bl_widget = GizmoGroups.Preselection
    bl_keymap = (*tool_generic,
                 (
                     Operators.InternalLinePen,
                     {"type": "LEFTMOUSE", "value": "PRESS", "any": True},
                     {"properties": None},
                 ),
                 )

    def draw_cursor(context, tool, xy):
        # Picking the tool puts the editor into the mode this tool works in.
        ensure_edit_mode(context, "PATTERN", "INTERNAL_POINT")

