"""Paint a bounded normal displacement on visible simulated cloth."""

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector, geometry

from ..declarations import Operators
from ..simulation.simulation_manager import simulation_manager as manager
from ._3d_pick_mesh import pick_simulated_triangle


def surface_sample(context, origin, ray):
    hit = pick_simulated_triangle(context, manager.simulator, origin, ray)
    if hit is None:
        return None
    mesh, triangle, point = hit
    item = manager.simulated_objects[mesh]
    obj = item["obj"]
    ids = item["triangles"].reshape(-1, 3)[triangle]
    rest = item["vertices"].reshape(-1, 3)
    # Use the solver triangle, never a generated rim or a subdivision face.
    key = obj.data.shape_keys.key_blocks.get("QYSim") if obj.data.shape_keys else None
    if key is None:
        return None
    world = [obj.matrix_world @ key.points[int(i)].co for i in ids]
    normal = geometry.normal(*world)
    if normal.length_squared < .5:
        return None
    if normal.dot(ray) > 0:
        normal.negate()
    # The last displayed mesh may lag the worker by a frame. Clamp the
    # material sample to the actual hit triangle before interpolation.
    foot = geometry.closest_point_on_tri(point, *world)
    uv = geometry.barycentric_transform(foot, *world, *(Vector(rest[i]) for i in ids))
    return mesh, uv, point, normal, triangle


class VIEW3D_OT_qmyi_fold_brush(bpy.types.Operator):
    bl_idname = Operators.FoldBrush
    bl_label = "Fold Brush"
    bl_options = {'BLOCKING'}

    def invoke(self, context, event):
        if not context.region_data or not manager.running or not context.scene.qmyi.simulation.enable_free_simulation:
            self.report({'WARNING'}, "Start free simulation to paint cloth")
            return {'CANCELLED'}
        if not manager.live_settings or manager.live_settings.solver != 'PDNewton':
            self.report({'WARNING'}, "Use PDNewton with Apply on start")
            return {'CANCELLED'}
        if not hasattr(manager.simulator, "brush_segment"):
            self.report({'WARNING'}, "Update Qianyi_DP to use the fold brush")
            return {'CANCELLED'}
        self.run = manager.live_id
        self.previous = None
        self.panel_index = None
        self.area = context.area
        try:
            if not self._sample(context, event):
                return {'CANCELLED'}
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.cancel(context)
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

    def _sample(self, context, event):
        r, view = context.region, context.region_data
        coord = (event.mouse_region_x, event.mouse_region_y)
        if not (0 <= coord[0] < r.width and 0 <= coord[1] < r.height):
            self.previous = None
            return False
        origin = view3d_utils.region_2d_to_origin_3d(r, view, coord)
        ray = view3d_utils.region_2d_to_vector_3d(r, view, coord).normalized()
        sample = surface_sample(context, origin, ray)
        if sample is None:
            self.previous = None
            return False
        mesh, uv, point, normal, triangle = sample
        panel = context.scene.qmyi.solver
        radius = panel.brush_radius_mm * .001
        invert = (panel.brush_mode == 'DENT') != bool(event.ctrl)
        height = panel.brush_height_mm * (-.001 if invert else .001)
        start = uv
        travel = -1.
        across = mesh != self.panel_index and self.panel_index is not None
        surface = hasattr(manager.simulator, "tool_weights")
        if across and (not surface or self.previous is None):
            return False
        if self.previous is not None:
            last, last_point, last_normal, last_sign = self.previous
            distance = (point-last_point).length
            short = distance < 4*radius and last_normal.dot(normal) > .25
            if across and (not short or last_sign != invert):
                return False
            if short and last_sign == invert:
                if surface:
                    # The backend checks the actual route, including the detour
                    # to a shared stitch when the hit is between mesh vertices.
                    spacing = max(manager.simulated_objects[i].get('granularity', 0.)
                                  for i in (self.panel_index, mesh)) * .001
                    travel = 1.75*distance + max(radius, 2.*spacing)
                elif (uv-last).length < 2*distance+radius:
                    start = last
        args = (mesh, tuple(start), tuple(uv), tuple(normal), radius, height)
        if surface:
            if not manager.simulator.brush_segment(*args, triangle=triangle, travel=travel):
                return False
        else:
            manager.simulator.brush_segment(*args)
        self.panel_index = mesh
        self.previous = uv, point, normal, invert
        return True

    def cancel(self, context):
        if self.run is not None and manager.live_id == self.run:
            manager.simulator.end_brush()
        self.run = None

    def modal(self, context, event):
        if (event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'} or
                not manager.running or self.run != manager.live_id or
                context.area != self.area or context.region_data is None):
            self.cancel(context)
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.cancel(context)
            return {'FINISHED'}
        if event.type == 'MOUSEMOVE':
            try:
                self._sample(context, event)
            except Exception as exc:
                self.cancel(context)
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
        return {'RUNNING_MODAL'}


register, unregister = bpy.utils.register_classes_factory((VIEW3D_OT_qmyi_fold_brush,))
