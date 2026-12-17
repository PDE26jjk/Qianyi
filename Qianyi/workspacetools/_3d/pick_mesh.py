from bpy.types import WorkSpaceTool

from ...declarations import GizmoGroups, Operators, WorkSpaceTools
from ..icons import tool_icon


class VIEW3D_T_qmyi_pick_mesh(WorkSpaceTool):
    bl_space_type = "VIEW_3D"
    bl_context_mode = 'OBJECT'
    bl_idname = WorkSpaceTools.PickMesh.value
    bl_label = "Grab Cloth"
    bl_description = "Drag the cloth in the 3D view during free simulation"
    bl_operator = Operators.Pick3D
    bl_icon = tool_icon(bl_idname)
    bl_widget = GizmoGroups.Preselection
    bl_keymap = ((
        Operators.Pick3D,
        {"type": "LEFTMOUSE", "value": "PRESS"},
        None,
    ),
    )
