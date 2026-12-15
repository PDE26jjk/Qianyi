import bpy
from bpy.types import Operator, Context
from bpy.utils import register_classes_factory

from ..declarations import Operators
from ..utilities.node_tree import get_active_node_tree


class NODE_OT_qmyi_generate_all_mesh(Operator):
    """Synchronize pattern meshes and their linked sewing grids"""
    bl_idname = Operators.GenerateAllMesh
    bl_label = "Rebuild Meshes"
    bl_options = {'REGISTER', 'UNDO'}

    pending_only: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context: Context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        project.rebuild_pending_meshes(force_all=not self.pending_only)
        for pattern in project.patterns:  # Report each rejected outline in the operator.
            if pattern.is_invalid:
                self.report({'WARNING'}, f"{pattern.name}: {pattern.mesh_error or 'invalid outline'}")
        context.area.tag_redraw()
        return {"FINISHED"}

class NODE_OT_qmyi_RemoveAllSimulationData(Operator):
    bl_idname = Operators.RemoveAllSimulationData
    bl_label = "RemoveAllSimulationData"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: Context):
        return get_active_node_tree(context) is not None

    def invoke(self, context, event):
        project = get_active_node_tree(context)
        for p in project.patterns:
            if p.mesh_object is not None:
                sim_pros = p.mesh_object.qmyi_simulation_props
                sim_pros.remove_shape_key(sim_pros.simulation_key_name)
        context.area.tag_redraw()
        return {"FINISHED"}

register, unregister = register_classes_factory((NODE_OT_qmyi_generate_all_mesh,NODE_OT_qmyi_RemoveAllSimulationData))
