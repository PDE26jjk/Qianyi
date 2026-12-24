import bpy
from bpy.types import Operator
from bpy.utils import register_classes_factory

from .. import global_data
from ..utilities.node_tree import get_active_node_tree, get_all_node_tree
from ..declarations import Operators, Panels


def update_fabrics_global_uuid_map(project):
    for f in project.fabrics:
        f.get_temp_data()
        global_data.uuid2obj[f.global_uuid] = f


class QY_OT_AddFabric(bpy.types.Operator):
    bl_idname = Operators.AddFabric
    bl_label = "Add Fabric"
    bl_description = "Add this fabric from the project"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        index = len(project.fabrics)
        project.fabrics.add()
        project.fabrics[index].name = "Fabric_" + str(index)
        import Qianyi_DP
        solver = context.scene.qmyi.solver
        project.fabrics[index].physical = (bool(getattr(Qianyi_DP, "__fabric_si__", False))
                                            and int(solver.constitutive_model_planar) == 1
                                            and int(solver.bending_model) != 0)
        project.active_fabric_index = index
        update_fabrics_global_uuid_map(project)

        context.area.tag_redraw()
        return {"FINISHED"}


class QY_OT_RemoveFabric(bpy.types.Operator):
    bl_idname = Operators.RemoveFabric
    bl_label = "Remove Fabric"
    bl_description = "Removes this fabric from the project"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        index = project.active_fabric_index
        if len(project.fabrics) <= 1:
            return {"CANCELLED"}
        if index < len(project.fabrics):
            project.fabrics.remove(index)
            update_fabrics_global_uuid_map(project)
            if index >= len(project.fabrics):
                project.active_fabric_index = len(project.fabrics) - 1
        else:
            return {"CANCELLED"}

        context.area.tag_redraw()
        return {"FINISHED"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)


class QY_OT_MoveFabric(bpy.types.Operator):
    bl_idname = Operators.ChangeFabricOrder
    bl_label = "Change Fabric Order"
    bl_description = "Moves this fabric in the list"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    move_up: bpy.props.IntProperty(options={"SKIP_SAVE", "HIDDEN"})

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        index = project.active_fabric_index
        if index < len(project.fabrics):
            next_step = 1 if not self.move_up else -1
            next_index = (index + next_step) % len(project.fabrics)
            project.fabrics.move(index, next_index)
            # move() only swap memory, we must modify global map by hand.

            update_fabrics_global_uuid_map(project)
            project.active_fabric_index = next_index
        else:
            return {"CANCELLED"}

        return {"FINISHED"}


class QY_OT_ConvertFabric(bpy.types.Operator):
    bl_idname = "qmyi.convert_fabric"
    bl_label = "Match current stiffness"
    bl_description = "Copy the current legacy coefficients into physical units using scene solver settings"
    bl_options = {"UNDO", "INTERNAL"}

    fabric_uuid: bpy.props.IntProperty(default=-1, options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        from ..qyapi import projects, QyapiError, transaction
        tree = get_active_node_tree(context)
        if tree is not None:
            index = tree.active_fabric_index
        else:
            obj = context.object
            if obj is None or not obj.qmyi_simulation_props.is_pattern_mesh:
                return {"CANCELLED"}
            props = obj.qmyi_simulation_props
            tree = props.pattern.project
            index = props.get_fabric_enum_value()
        if not 0 <= index < len(tree.fabrics):
            return {"CANCELLED"}
        fabric = tree.fabrics[index]
        if self.fabric_uuid != -1 and fabric.global_uuid != self.fabric_uuid:
            return {"CANCELLED"}
        # The public converter addresses its target by name.
        if (sum(t.name == tree.name for t in get_all_node_tree()) != 1
                or sum(f.name == fabric.name for f in tree.fabrics) != 1):
            self.report({"ERROR"}, "Use unique project and fabric names before converting")
            return {"CANCELLED"}
        try:
            with transaction("Match current stiffness", push=False):
                projects.convert_fabric(fabric.name, project=tree.name)
        except QyapiError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


register, unregister = register_classes_factory(
    (QY_OT_AddFabric, QY_OT_RemoveFabric, QY_OT_MoveFabric, QY_OT_ConvertFabric))
