import bpy

from ...utilities.console import console
from ... import declarations
from . import VIEW_3D_PT_qmyi_base
from ...utilities.node_tree import get_all_node_tree


def _active_pattern(context):
    obj = context.object
    if context.mode != 'OBJECT' or obj is None or obj.type != 'MESH':
        return None
    try:
        pattern = obj.qmyi_simulation_props.pattern
        if pattern is not None and pattern.mesh_object == obj:
            return pattern
    except (ReferenceError, ValueError):
        pass
    return None


def _can_edit_simulation(operator):
    from ...qyapi import sim

    if sim._session.unsynced:
        operator.poll_message_set("Sync or discard pending simulation results first")
        return False
    return True


class QMYI_OT_reset_pattern_simulation(bpy.types.Operator):
    bl_idname = "qmyi.reset_pattern_simulation"
    bl_label = "Reset Active Pattern"
    bl_description = "Stop simulation and cache playback, then copy QYBasis to QYSim only on the active pattern"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        if _active_pattern(context) is None:
            return False
        mesh = context.object.data
        if not mesh.is_editable or mesh.users - int(mesh.use_fake_user) > 1:
            cls.poll_message_set("The pattern needs an editable, single-user mesh")
            return False
        keys = mesh.shape_keys
        if not keys or not keys.is_editable or not all(k in keys.key_blocks for k in ("QYBasis", "QYSim")):
            cls.poll_message_set("The pattern needs editable QYBasis and QYSim keys")
            return False
        return _can_edit_simulation(cls)

    def execute(self, context):
        from ...qyapi import sim

        sim._begin_pattern_edit(context.scene)
        sim._restore_rest_pose(context.object)
        return {'FINISHED'}


class QMYI_OT_zero_pattern_layers(bpy.types.Operator):
    bl_idname = "qmyi.zero_pattern_layers"
    bl_label = "Zero Project Cloth Layers"
    bl_description = ("Stop simulation and cache playback and set all cloth layers in this project to zero. "
                      "Keep poses and collider layers")
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        pattern = _active_pattern(context)
        return pattern is not None and pattern.project.is_editable and _can_edit_simulation(cls)

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        from ...qyapi import sim

        project = _active_pattern(context).project
        changed = [p for p in project.patterns if p.collision_layer != 0]
        if not changed:
            return {'CANCELLED'}
        sim._begin_pattern_edit(context.scene)
        for pattern in changed:
            pattern.collision_layer = 0
        return {'FINISHED'}


class QY_PT_simulation_object(VIEW_3D_PT_qmyi_base):
    bl_category = "Qianyi"
    bl_label = "Simulation props"
    bl_idname = declarations.Panels.SimulationObject
    bl_category = "Qianyi"

    def draw(self, context):
        layout = self.layout
        obj = context.object
        if obj and obj.qmyi_simulation_props:
            props = obj.qmyi_simulation_props
            if props.is_pattern_mesh:
                try:
                    pattern = props.pattern
                    layout.label(text=f"pattern: {pattern.name}")
                    layout.prop(pattern, "simulation_state")
                    if pattern.simulation_state == 'STIFFENED':
                        layout.prop(pattern, "stiffness_scale")
                    layout.operator("qmyi.reset_pattern_simulation", icon='LOOP_BACK')
                    layout.prop(pattern, "collision_layer")
                    if any(p.collision_layer != 0 for p in pattern.project.patterns):
                        hint = layout.box()
                        hint.label(text="After fitting, zero cloth layers", icon='INFO')
                        hint.operator("qmyi.zero_pattern_layers")
                    layout.prop(pattern, "pressure")
                    fabric = pattern.fabric
                    # assert fabric is not None
                    # console.print( pattern ,pattern.fabric_uuid)
                    layout.prop(props,'fabric_enum')
                    box = layout.box()
                    box.label(text=f"fabric: {fabric.name}")
                    box.prop(fabric, "thickness")
                    box.prop(fabric, "friction")
                    box.prop(fabric, "weight")
                    box.prop(fabric, "color")
                    box.prop(fabric, "stretch")
                    # box.prop(fabric, "shear")
                    box.prop(fabric, "bending")
                except Exception as e:
                    console.warning(f"{e}")
                    layout.operator("qmyi.simulation_refresh")
            else:
                layout.label(text=f"As Collider")
                layout.prop(props, "participate_in_simulation")
                layout.prop(props, "vertices_updated_every_frame")
                layout.prop(props, "collision_layer")


class SimulationDataRefreshOperator(bpy.types.Operator):
    bl_idname = "qmyi.simulation_refresh"
    bl_label = "Refresh"

    def execute(self, context):
        qmyi = context.scene.qmyi
        scene_props = qmyi.simulation
        scene_props.enable_free_simulation = False
        projects = get_all_node_tree()
        for project in projects:
            project.get_default_fabric()
            for fabric in project.fabrics:
                fabric.get_temp_data()
            project.update_all(forced=True)
        return {'FINISHED'}
