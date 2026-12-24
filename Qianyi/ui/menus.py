from bpy.types import Menu

from ..declarations import Operators, WorkSpaceTools


class NODE_MT_qmyi_pattern(Menu):
    bl_label = "Create Pattern"
    bl_idname = "NODE_MT_qmyi_pattern"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.operator("wm.tool_set_by_id", text="Rectangle Pattern",
                        icon='MESH_PLANE').name = WorkSpaceTools.AddPoly.value
        layout.operator("wm.tool_set_by_id", text="Pattern Pen",
                        icon='GREASEPENCIL').name = WorkSpaceTools.PatternPen.value
        layout.separator()
        layout.operator(Operators.ConvertCurve, icon='CURVE_BEZCURVE')


class NODE_MT_qmyi_corner(Menu):
    """The corner tools: one mode per entry, in a menu of their own.

    The editor's context menu offers this instead of a row of three buttons. A
    row of buttons is what made that menu as wide as the editor, and the three
    modes are one step away here instead of taking a line each.
    """

    bl_label = "Corner"
    bl_idname = "NODE_MT_qmyi_corner"

    def draw(self, context):
        layout = self.layout
        # Named explicitly: these ask for Blender's redo panel once they have run,
        # and only the invoke path does that. A menu's own call context is not
        # something to rely on here.
        layout.operator_context = 'INVOKE_DEFAULT'
        layout.operator(Operators.Corner2D, text="round").mode = "ROUND"
        layout.operator(Operators.Corner2D, text="chamfer").mode = "CHAMFER"
        layout.operator(Operators.Corner2D, text="hollow").mode = "CONCAVE"
