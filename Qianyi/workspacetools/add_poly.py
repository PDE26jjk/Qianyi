import bpy
from bpy.types import WorkSpaceTool

from ..keymaps import tool_generic
from ..declarations import GizmoGroups, Operators, WorkSpaceTools
from .icons import tool_icon


class NODE_T_qmyi_add_poly(WorkSpaceTool):
    bl_space_type = "NODE_EDITOR"
    bl_context_mode = None
    bl_idname = WorkSpaceTools.AddPoly.value
    bl_label = "Rectangle Pattern"
    bl_description = "Click two opposite corners to draw a rectangular pattern"
    bl_operator = Operators.AddPoly
    bl_icon = tool_icon(bl_idname)
    bl_widget = GizmoGroups.Preselection
    bl_keymap = (*tool_generic,
                 (
                     Operators.AddPoly,
                     {"type": "LEFTMOUSE", "value": "PRESS", "any": True},
                     {"properties": None},
                 ),
                 )
