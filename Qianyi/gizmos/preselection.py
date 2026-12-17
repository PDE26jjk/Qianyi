import bpy
import gpu
from bpy.types import Gizmo, GizmoGroup

from ..utilities.console import console
from . import TempDrawManager
from ..utilities.node_tree import get_active_node_tree
from .. import global_data
from ..declarations import Gizmos, GizmoGroups


class NODE_GGT_qmyi_preselection(GizmoGroup):
    bl_idname = GizmoGroups.Preselection
    bl_label = "preselection ggt"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "WINDOW"
    bl_options = {"SELECT"}

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def setup(self, context):
        self.gizmo = self.gizmos.new(NODE_GT_qmyi_preselection.bl_idname)


class NODE_GT_qmyi_preselection(Gizmo):
    bl_idname = Gizmos.Preselection

    __slots__ = ()

    def draw(self, context):
        pass

    def test_select(self, context, location):
        qmyi = context.scene.qmyi
        if qmyi is None or len(global_data.temp_data) == 0:
            bpy.context.workspace.status_text_set(
                f"Qianyi Not initiated!")
            raise Exception("Qianyi is not initiated!")
        mouse_x, mouse_y = location
        # res = context.region.view2d.region_to_view(mouse_x, mouse_y)
        draw_manager: TempDrawManager = global_data.temp_draw_manager
        draw_manager.refresh_pick(context, (mouse_x, mouse_y))
        # bpy.context.workspace.status_text_set(f"test_select {mouse_x, mouse_y,}, uuid: {uuid},obj:{qmyi.hover_object}")

        return -1
