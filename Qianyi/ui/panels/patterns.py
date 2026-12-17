import bpy
from bpy.types import Context

from ...global_data import get_obj_by_uuid
from ...utilities.node_tree import get_active_node_tree
from ...declarations import Panels,Operators
from ...model.pattern import VALIDITY_UNKNOWN
from . import NODE_PT_qmyi_base



class QY_PT_patterns(NODE_PT_qmyi_base):
    bl_category = "Pattern"
    bl_label = "Patterns"
    bl_idname = Panels.Patterns
    # bl_options = {""}
    bl_order = 0

    def draw(self, context: Context):
        layout = self.layout
        # qmyi = context.scene.qmyi
        row = layout.row(align=False)
        project = get_active_node_tree(context)
        if project is None:
            row.label("No project editing")
            return
        # box = layout.box()
        pattern = None
        if project.active_pattern_index < len(project.patterns):
            pattern = project.patterns[project.active_pattern_index]
        col = row.column(align=True)
        col.template_list(QY_UL_PatternList.__name__, "Patterns", project, "patterns", project, "active_pattern_index", rows=4)
        col = row.column(align=True)

        subrow = col.row(align=True)
        subrow.enabled = pattern is not None
        subrow.operator(Operators.RemovePattern, text="", icon="REMOVE")
        col.separator()
        subrow = col.row(align=True)
        subrow.enabled = pattern is not None and filter_name[None] == ""
        subrow.operator(Operators.ChangePatternOrder, text="", icon="TRIA_UP").move_up = True
        subrow = col.row(align=True)
        subrow.enabled = pattern is not None and filter_name[None] == ""
        subrow.operator(Operators.ChangePatternOrder, text="", icon="TRIA_DOWN").move_up = False


class QY_PT_patterns_default(NODE_PT_qmyi_base):
    """Expose the essential pattern controls in Blender's default sidebar tab."""

    bl_category = "Group"
    bl_label = "Pattern"
    bl_idname = "NODE_PT_QianyiPatternDefault"
    bl_order = 0

    def draw(self, context: Context):
        layout = self.layout
        project = get_active_node_tree(context)
        if project is None:
            layout.label(text="No project editing")
            return
        pattern = None
        if project.active_pattern_index < len(project.patterns):
            pattern = project.patterns[project.active_pattern_index]
        row = layout.row()
        row.template_list(QY_UL_PatternList.__name__, "PatternsDefault",
                          project, "patterns", project, "active_pattern_index", rows=3)
        if pattern is None:
            return
        box = layout.box()
        box.label(text=pattern.name, icon="MESH_GRID")
        box.prop(pattern, "simulation_state")
        if pattern.simulation_state == "STIFFENED":
            box.prop(pattern, "stiffness_scale")


filter_name = {None:""}


class QY_UL_PatternList(bpy.types.UIList):

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row()
        state_icons = {
            "SIMULATE": "PHYSICS",
            "EXCLUDED": "HIDE_ON",
            "FROZEN": "LOCKED",
            "STIFFENED": "MODIFIER",
        }
        if item.mesh_pending:
            row_icon = "FILE_REFRESH"
        elif item.is_invalid:
            row_icon = "ERROR"
        else:
            row_icon = state_icons.get(str(item.simulation_state), "MESH_GRID")
        row.label(text="", icon=row_icon)
        row.prop(item, "name", emboss=False, text="")

    def filter_items(self, context, data, propname):
        global filter_name
        # qmyi = context.scene.qmyi
        patterns = getattr(data, propname)
        helper_funcs = bpy.types.UI_UL_list

        flt_flags = []

        if self.filter_name:
            flt_flags = helper_funcs.filter_items_by_name(self.filter_name, self.bitflag_filter_item, patterns, "name",
                                                          reverse=False)
        if not flt_flags:
            flt_flags = [self.bitflag_filter_item] * len(patterns)

        filter_name[None] = self.filter_name

        return flt_flags, []



class QY_PT_patternProperty(NODE_PT_qmyi_base):
    bl_parent_id = Panels.Patterns
    bl_idname = Panels.PatternProperty
    bl_label = "Property"
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    # bl_category = "Pattern"
    # bl_options = {"DEFAULT_CLOSED", "HEADER_LAYOUT_EXPAND"}
    bl_order = 1

    def draw(self, context):
        layout = self.layout
        project = get_active_node_tree(context)
        row = layout.row()
        if project is None:
            return
        # box = layout.box()
        pattern = None
        if project.active_pattern_index < len(project.patterns):
            pattern = project.patterns[project.active_pattern_index]
        else:
            return
        if get_obj_by_uuid(pattern.global_uuid) is None:
            return

        col = layout.column(align=True)
        col.prop(pattern, "granularity")
        col.prop(pattern, "anchor")

        col = layout.column(align=False)
        col.prop(pattern, "rotation")
        col.prop(pattern, "grain_dir")
        col.prop(pattern, "pressure")
        col.prop(pattern, "simulation_state")
        if pattern.simulation_state == 'STIFFENED':
            col.prop(pattern, "stiffness_scale")
        col.prop(context.scene.qmyi, "show_grain_dir")
        row = layout.row(align=True)
        row.operator_context = 'INVOKE_REGION_WIN'
        row.label(text="Symmetry")
        axis = pattern.sketch.symmetry_axis if pattern.sketch else 'OFF'
        for value in ('X', 'Y'):  # One button per editor axis.
            row.operator("qmyi.pattern_symmetry", text=value, depress=axis == value).axis = value
        if axis != 'OFF':
            row.operator("qmyi.pattern_symmetry", text="Off").axis = 'OFF'

        box = layout.box()
        box.label(text="Outline", icon="ERROR" if pattern.is_invalid else 'INFO')
        box.prop(context.scene.qmyi, "interactive_self_intersection_check")
        box.prop(context.scene.qmyi, "auto_rebuild_mesh")
        pending = sum(p.mesh_pending for p in project.patterns)  # One flag per RNA pattern.
        if pending:
            box.label(text=f"Pending meshes: {pending}", icon="INFO")
        action = box.operator(Operators.GenerateAllMesh,
                              text="Rebuild Pending" if pending else "Rebuild All",
                              icon="FILE_REFRESH")
        action.pending_only = bool(pending)
        if not context.scene.qmyi.interactive_self_intersection_check:
            box.label(text="interactive edits are not checked")
        if pattern.is_invalid:
            if pattern.sewing_error:
                box.label(text="Repair the highlighted seam", icon="ERROR")
                box.label(text=pattern.sewing_error)
            elif pattern.mesh_error:
                box.label(text=pattern.mesh_error, icon="ERROR")
                box.label(text="no mesh could be built for this pattern")
            else:
                box.label(text="this outline crosses itself" if pattern.invalid_point is not None
                          else "this outline is not a closed loop", icon="ERROR")
                box.label(text="a simulation will not start while it does")
        elif pattern.validity_state == VALIDITY_UNKNOWN:
            box.label(text="not checked yet")

