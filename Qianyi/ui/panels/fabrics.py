import bpy
from bpy.types import Context

from ...utilities.node_tree import get_active_node_tree
from ...declarations import Panels, Operators
from . import NODE_PT_qmyi_base


class QY_PT_fabrics(NODE_PT_qmyi_base):
    bl_category = "Fabric"
    bl_label = "Fabrics"
    bl_idname = Panels.Fabrics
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
        fabric = None
        if 0 <= project.active_fabric_index < len(project.fabrics):
            fabric = project.fabrics[project.active_fabric_index]
        col = row.column(align=True)
        col.template_list(QY_UL_FabricList.__name__, "Fabrics", project, "fabrics", project, "active_fabric_index",
                          rows=4)
        col = row.column(align=True)

        # col.operator(Operators.AddProject, text="", icon="ADD")
        # console_print("filter_name="+filter_name[None])
        col.operator(Operators.AddFabric, text="", icon="ADD")
        subrow = col.row(align=True)
        subrow.enabled = fabric is not None and len(project.fabrics) > 1
        subrow.operator(Operators.RemoveFabric, text="", icon="REMOVE")
        col.separator()
        subrow = col.row(align=True)
        subrow.enabled = fabric is not None and filter_name[None] == ""
        subrow.operator(Operators.ChangeFabricOrder, text="", icon="TRIA_UP").move_up = True
        subrow = col.row(align=True)
        subrow.enabled = fabric is not None and filter_name[None] == ""
        subrow.operator(Operators.ChangeFabricOrder, text="", icon="TRIA_DOWN").move_up = False


filter_name = {None: ""}


class QY_UL_FabricList(bpy.types.UIList):

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row()
        row.label(text="", icon="SCRIPT")
        row.prop(item, "name", emboss=False, text="")

    def filter_items(self, context, data, propname):
        global filter_name
        # qmyi = context.scene.qmyi
        fabrics = getattr(data, propname)
        helper_funcs = bpy.types.UI_UL_list

        flt_flags = []

        if self.filter_name:
            flt_flags = helper_funcs.filter_items_by_name(self.filter_name, self.bitflag_filter_item, fabrics, "name",
                                                          reverse=False)
        if not flt_flags:
            flt_flags = [self.bitflag_filter_item] * len(fabrics)

        filter_name[None] = self.filter_name

        return flt_flags, []


class QY_PT_fabricProperty(NODE_PT_qmyi_base):
    bl_parent_id = Panels.Fabrics
    bl_idname = Panels.FabricProperty
    bl_label = "Property"
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_order = 1

    def draw(self, context):
        project = get_active_node_tree(context)
        if project is not None and 0 <= project.active_fabric_index < len(project.fabrics):
            draw_fabric_properties(self.layout, context, project.fabrics[project.active_fabric_index])


def draw_fabric_properties(layout, context, fabric):
    """Use the same controls for the editor selection and the 3D pattern assignment."""
    col = layout.column(align=True)
    col.prop(fabric, "thickness", text="Thickness (mm)")
    col.prop(fabric, "friction")
    col.prop(fabric, "weight", text="Mass (g/m²)")
    # Display colour: what the pattern editor fills this fabric's patterns
    # with in the "Solid" display mode. It is not a simulation parameter.
    col.prop(fabric, "color")
    col.separator()
    import Qianyi_DP
    if not getattr(Qianyi_DP, "__fabric_si__", False):
        col.label(text="Physical mode needs newer QYDP", icon="INFO")
    col.prop(fabric, "physical")
    solver = context.scene.qmyi.solver
    if not fabric.physical:
        col.label(text="Membrane multipliers")
        for i, key in enumerate(("Weft", "Warp", "Shear")):  # One scalar per material direction.
            col.prop(fabric, "stretch", index=i, text=key)
        col.label(text="Hinge multipliers")
        for i, key in enumerate(("Along weft", "Along warp", "Shared offset")):
            col.prop(fabric, "bending", index=i, text=key)
        col.operator("qmyi.convert_fabric", icon="ARROW_LEFTRIGHT").fabric_uuid = fabric.global_uuid
        return
    if int(solver.constitutive_model_planar) != 1 or int(solver.bending_model) == 0:
        col.label(text="Requires FEM_BW + GN or AOGS", icon="ERROR")
    col.row(align=True).prop(fabric, "fabric_view", expand=True)
    col.separator()
    if fabric.fabric_view == "DESIGN":
        col.prop(fabric, "stretch_weft", slider=True)
        col.prop(fabric, "stretch_warp", slider=True)
        col.prop(fabric, "shear_resistance", slider=True)
        col.separator()
        col.prop(fabric, "bend_weft", slider=True)
        col.prop(fabric, "bend_warp", slider=True)
        col.label(text="Higher values resist deformation", icon="INFO")
        u, v, shear = fabric.membrane_n_m
        if (not 10. <= min(u, v) <= max(u, v) <= 100000. or not 1. <= shear <= 10000.
                or min(fabric.flexural_unm) < .029999 or max(fabric.flexural_unm) > 30000.):
            col.label(text="Outside slider range. Use Units", icon="ERROR")
    elif fabric.fabric_view == "SI":
        col.label(text="Membrane (N/m)")
        for i, key in enumerate(("Warp", "Weft", "Shear")):  # Each component has its own units.
            col.prop(fabric, "membrane_n_m", index=i, text=key)
        col.separator()
        col.label(text="Bending (µN·m)")
        for i, key in enumerate(("Warp", "Weft")):
            col.prop(fabric, "flexural_unm", index=i, text=key)
    else:
        col.label(text="Nominal stretch at 10 N/m (%)")
        col.prop(fabric, "warp_extension")
        col.prop(fabric, "weft_extension")
        col.prop(fabric, "membrane_n_m", index=2, text="Shear (N/m)")
        col.separator()
        col.label(text="Bending length (mm)")
        col.prop(fabric, "warp_length")
        col.prop(fabric, "weft_length")
        col.label(text="Longer bends less", icon="INFO")
