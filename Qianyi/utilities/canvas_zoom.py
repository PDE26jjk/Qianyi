"""Extra magnification in a pattern canvas, entirely through public Blender APIs."""
from contextlib import contextmanager

import bpy
from bpy.app.handlers import persistent
from mathutils import Matrix

from .node_tree import get_active_node_tree

_views = {}
_keymaps = []
_drawing = False


@persistent
def clear_views(_=None):
    _views.clear()


def transform(region):
    # The pointer is only a transient identity. Never dereference it.
    return _views.get(region.as_pointer(), (1., 0., 0.)) if _views else (1., 0., 0.)


def canvas_point(region, x, y):
    scale, dx, dy = transform(region)
    u, v = region.view2d.region_to_view(x, y)
    return (u-dx)/scale, (v-dy)/scale


def screen_point(region, x, y, *, clip=False):
    scale, dx, dy = transform(region)
    return region.view2d.view_to_region(x*scale+dx, y*scale+dy, clip=clip)


def magnify(region, x, y, direction):
    """Keep the material coordinate under the pointer invariant across a wheel step."""
    scale, dx, dy = transform(region)
    if direction == 0:
        _views.pop(region.as_pointer(), None)
        return
    u, v = region.view2d.region_to_view(x, y)
    new = min(16., max(.2, scale * (1.25 if direction > 0 else .8)))
    if abs(new-1.) < 1.e-5 or (scale-1.)*(new-1.) < 0:
        new = 1.
    # Keep the pan when returning to native magnification after moving the pointer.
    ox, oy = u - (u-dx)*new/scale, v - (v-dy)*new/scale
    if new == 1. and abs(ox)+abs(oy) < 1.e-5:
        _views.pop(region.as_pointer(), None)
    else:
        _views[region.as_pointer()] = new, ox, oy


@contextmanager
def projection(region):
    global _drawing
    scale, dx, dy = transform(region)
    if _drawing or (scale == 1. and not dx and not dy):
        yield
        return
    import gpu
    matrix = Matrix(((scale, 0, 0, dx), (0, scale, 0, dy), (0, 0, 1, 0), (0, 0, 0, 1)))
    with gpu.matrix.push_pop_projection():
        gpu.matrix.load_projection_matrix(gpu.matrix.get_projection_matrix() @ matrix)
        _drawing = True
        try:
            yield
        finally:
            _drawing = False


class QY_OT_canvas_zoom(bpy.types.Operator):
    bl_idname = "qmyi.canvas_zoom"
    bl_label = "Pattern Detail Zoom"
    bl_description = "Magnify the pattern around the cursor or reset extra zoom"
    direction: bpy.props.IntProperty(default=0, min=-1, max=1, options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "NODE_EDITOR" and get_active_node_tree(context) is not None

    def invoke(self, context, event):
        if self.direction == 0:
            return self.execute(context)
        region = context.region
        if region.type != 'WINDOW':
            return {'PASS_THROUGH'}
        scale = transform(region)[0]
        if scale == 1.:
            # Keep ordinary Blender navigation while the native view can zoom.
            left = region.view2d.region_to_view(0, 0)[0]
            right = region.view2d.region_to_view(region.width, 0)[0]
            units = abs(right-left) / max(1, region.width)
            if (self.direction > 0 and units > 1 / 2.1) or (self.direction < 0 and units < 18):
                return {'PASS_THROUGH'}
        magnify(region, event.mouse_region_x, event.mouse_region_y, self.direction)
        self.refresh(context)
        return {'FINISHED'}

    def execute(self, context):
        for region in context.area.regions:  # The button is in the header, the transform in the canvas.
            if region.type == 'WINDOW':
                magnify(region, 0, 0, 0)
        self.refresh(context)
        return {'FINISHED'}

    @staticmethod
    def refresh(context):
        from .. import global_data
        manager = global_data.temp_draw_manager
        if manager:
            manager.id_pass_dirty = True
        context.area.tag_redraw()


def register():
    bpy.utils.register_class(QY_OT_canvas_zoom)
    bpy.app.handlers.load_pre.append(clear_views)
    config = bpy.context.window_manager.keyconfigs.addon
    if config is not None and not bpy.app.background:
        km = config.keymaps.new(name='View2D', space_type='EMPTY', region_type='WINDOW')
        for event, direction in (('WHEELINMOUSE', 1), ('WHEELOUTMOUSE', -1)):
            item = km.keymap_items.new('qmyi.canvas_zoom', event, 'PRESS', head=True)
            item.properties.direction = direction
            _keymaps.append((km, item))


def unregister():
    for km, item in _keymaps:  # Remove our entries only, including during add-on reloads.
        km.keymap_items.remove(item)
    _keymaps.clear()
    if clear_views in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(clear_views)
    clear_views()
    bpy.utils.unregister_class(QY_OT_canvas_zoom)
