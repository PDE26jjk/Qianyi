import bpy
import numpy as np
from bpy_extras import view3d_utils
from bpy.props import FloatVectorProperty, BoolProperty
from bpy.types import Context, Operator
from bpy.utils import register_classes_factory
from mathutils import Vector, geometry

from ..utilities.console import console_print
from .states.IState import IState
from .states.PointSelectionState import PointPickState, MouseOperator
from .states.StatefulOperator import StateOperator, ReturnState
from .. import global_data
from ..declarations import Operators
from ..simulation.simulation_manager import simulation_manager


def get_camera_frame_data(context):
    """获取当前视口的相机坐标系数据"""
    rv3d = context.region_data
    # 视角矩阵的逆矩阵，其第三列（索引2）就是视口看向的世界方向
    view_matrix = rv3d.view_matrix.inverted()
    view_direction = view_matrix.to_3x3() @ Vector((0, 0, -1))

    return {
        'view_direction': view_direction.normalized(),
        'view_matrix': view_matrix,
        'view_location': view_matrix.to_translation()
    }


def get_mouse_position_on_plane(context, event, plane_point, plane_normal):
    """
    将当前鼠标位置投影到指定的平面上
    plane_point: 平面上的一点（通常是初始命中点）
    plane_normal: 平面的法线（通常是相机的视方向）
    """
    region = context.region
    rv3d = context.region_data
    coord = (event.mouse_region_x, event.mouse_region_y)

    # 1. 计算当前鼠标位置产生的射线
    ray_origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
    ray_direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)

    # 2. 计算射线与平面的交点
    # 公式：Intersection of line (P0, V) and plane (P_plane, N_plane)
    hit_location = geometry.intersect_line_plane(
        ray_origin,
        ray_origin + ray_direction,
        plane_point,
        plane_normal
    )

    return hit_location


def pick_simulated_triangle(context, simulator, origin, direction):
    """Use the visible surface for occlusion and the solver for triangle IDs."""
    if simulation_manager.need_to_set_data:
        return None
    depsgraph = context.evaluated_depsgraph_get()
    success, location, _, polygon, obj, _ = context.scene.ray_cast(
        depsgraph=depsgraph, origin=origin, direction=direction)
    if not success or obj.type != 'MESH' or not obj.qmyi_simulation_props.is_pattern_mesh:
        return None

    # Excluded meshes can retain an old index. Solidify rims have no cloth face.
    index = obj.qmyi_simulation_props.simulation_index
    active = simulation_manager.simulated_objects
    if not 0 <= index < len(active) or active[index]['obj'] != obj:
        return None
    polygons = obj.evaluated_get(depsgraph).data.polygons
    if not 0 <= polygon < len(polygons) or polygons[polygon].loop_total != 3:
        return None

    triangles = active[index]['triangles'].reshape(-1, 3)
    if hasattr(simulator, 'ray_pick'):
        hit = simulator.ray_pick(tuple(origin), tuple(direction))
        if hit is None:
            return None
        mesh, triangle, point, _ = hit
        if mesh != index or not 0 <= triangle < len(triangles):
            return None
        return index, triangle, Vector(point)

    # Legacy builds can only use a face whose three corners still match the
    # exact triangle sent to the solver. Never guess a generated shell's ID.
    if not 0 <= polygon < len(triangles):
        return None
    if not np.array_equal(polygons[polygon].vertices, triangles[polygon]):
        return None
    return index, polygon, location


class VIEW3D_OT_qmyi_pick3d(Operator, StateOperator):
    bl_idname = Operators.Pick3D
    bl_label = "pick mesh"
    bl_options = {'BLOCKING', 'REGISTER'}

    origin_mouse_location: FloatVectorProperty(size=2, default=(0.0, 0.0), options={"SKIP_SAVE"})

    # initialized: BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context: Context):
        qmyi = context.scene.qmyi
        res = qmyi.simulation.enable_free_simulation
        # console_print("VIEW3D_OT_pick_mesh poll", res)
        return res
        # return True

    def setup_state_machine(self, context):
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        console_print("setup_state_machine")
        # context.window_manager.modal_handler_add(self)

        p1state = self.register_state(PointPickState())
        p2state = self.register_state(PointPickState(MouseOperator.RELEASE))
        self.origin_mouse_location = (0.0, 0.0)

        # self.initialized = False
        self.hit = False
        import Qianyi_DP as qydp
        simulator = qydp.simulator

        def cb1(_self, _context):
            co = _self.point_position
            self.origin_mouse_location = co
            region, rv3d = _context.region, _context.region_data
            coord = _self.event.mouse_region_x, _self.event.mouse_region_y
            origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
            direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord).normalized()
            hit = pick_simulated_triangle(_context, simulator, origin, direction)
            if hit is None:
                return
            mesh, triangle, point = hit
            self.pick_index = simulator.pick_triangle(mesh, triangle, np.asarray(point))
            if self.pick_index >= 0:
                self.initial_hit_location = point
                self.hit = True

        p1state.succeed_cb.append(cb1)

        def cb2(_self, _context):
            if not self.hit:
                return
            co = _self.point_position
            loc = list(self.origin_mouse_location)
            offset = list(co[:])
            offset[0] -= loc[0]
            offset[1] -= loc[1]
            cam_data = get_camera_frame_data(context)

            # 计算当前鼠标在“初始点击平面”上的世界坐标
            current_world_pos = get_mouse_position_on_plane(
                context,
                _self.event,
                self.initial_hit_location,
                cam_data['view_direction']
            )
            simulator.pick_triangle_update(self.pick_index, np.array(current_world_pos))
            # console_print(current_world_pos)
            # context.area.tag_redraw()

        p2state.data_change_cb.append(cb2)

        def cb3(_self, _context):
            if self.hit:
                simulator.pick_triangle_remove(self.pick_index)

        p2state.succeed_cb.append(cb3)
        self.define_transition(p1state, p2state)

    # def fini(self, context: Context):
    #     # self.draw_manager.clear()
    #     context.area.tag_redraw()


register, unregister = register_classes_factory((VIEW3D_OT_qmyi_pick3d,))
