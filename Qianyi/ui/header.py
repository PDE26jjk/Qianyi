import bpy
import platform

from ..utilities.node_tree import get_active_node_tree


def _has_any_debug_colors():
    """Whether the engine has applied a frame to any mesh in the scene."""
    from ..simulation.simulation_manager import simulation_manager
    if (bpy.context.scene.qmyi.pattern_display_mode == 'DEBUG'
            and (simulation_manager.contact_check or {}).get('_colors')):
        return True
    for obj in bpy.data.objects:
        if obj.type == 'MESH' and simulation_manager.has_simulation_frame(obj):
            return True
    return False


class SN_PT_HeaderSettings(bpy.types.Panel):
    bl_idname = "SN_PT_HeaderSettings"
    bl_label = "Settings"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "HEADER"

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene.sn, "insert_sockets")
        layout.prop(
            context.preferences.view,
            "show_tooltips_python",
            text="Show Python Tooltips",
        )


def header_prepend(self, context):
    if get_active_node_tree(context) is not None:
        layout = self.layout
        layout.menu("NODE_MT_qmyi_pattern")




def header_append(self, context):
    if get_active_node_tree(context) is not None:
        layout = self.layout

        row = layout.row()
        qmyi = context.scene.qmyi


        sub_row = row.row(align=True)
        sub_row.prop_enum(qmyi, "edit_mode", 'PATTERN', text="")
        sub_row.prop_enum(qmyi, "edit_mode", 'EDGE', text="")
        sub_row.prop_enum(qmyi, "edit_mode", 'SEWING', text="")
        row.separator()
        # What the pattern editor draws for each pattern. The modes only change
        # the drawing; stress and debug read the colours the engine wrote into
        # each mesh, so they say so while no frame has produced any.
        row.prop(qmyi, "pattern_display_mode", text="")
        from ..gizmos.measurements import preferences
        prefs = preferences(context)
        if prefs is not None:
            row.prop(prefs, "show_measurements", text="", icon='DRIVER_DISTANCE', toggle=True)
        if qmyi.pattern_display_mode in ('STRESS', 'DEBUG') and not _has_any_debug_colors():
            row.label(text="no simulation data yet", icon='ERROR')
        # The same button the outliner and the UV editor use for their selection
        # sync: one toggle in the header, on the scene's Qianyi settings.
        row.prop(qmyi, "sync_selection", icon='UV_SYNC_SELECT', text="")
        # col = sub_row.column(align=True)
        # col.label(text="header_append...")



# def node_info_append(self, context):
#     layout = self.layout
#     node = context.space_data.node_tree.nodes.active
#     if getattr(node, "is_sn", False):
#         layout.operator(
#             "wm.url_open", text="Node Documentation", icon="QUESTION"
#         ).url = ""
