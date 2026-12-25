import bpy
from bpy.types import Context, Operator
from bpy.utils import register_class, unregister_class

from . import global_data
from .utilities import canvas_zoom
from .declarations import Panels

draw_handle = None


def node_draw_callback():
    manager = global_data.temp_draw_manager
    if manager is None:
        return
    context = bpy.context
    tree = getattr(context.space_data, "node_tree", None)
    if tree is not None and tree.bl_idname == Panels.QianyiNodeTree:
        with canvas_zoom.projection(context.region):
            manager.draw(context)


def ensure_draw_handler():
    global draw_handle
    if draw_handle is None and not bpy.app.background:
        draw_handle = bpy.types.SpaceNodeEditor.draw_handler_add(
            node_draw_callback, (), 'WINDOW', 'POST_VIEW'
        )


class DrawNodeEditorOperator(Operator):
    bl_idname = "view3d.qmyi_register_draw_cb"
    bl_label = "Register Draw Callback"
    bl_options = {'INTERNAL'}

    def execute(self, context: Context):
        ensure_draw_handler()
        return {"FINISHED"}


def end():
    global draw_handle
    if draw_handle:
        bpy.types.SpaceNodeEditor.draw_handler_remove(draw_handle, 'WINDOW')
        draw_handle = None


def register():
    canvas_zoom.register()
    register_class(DrawNodeEditorOperator)
    # A restored node editor may paint only once before the first pointer
    # event. Install the callback before that draw. GPU work stays in draw().
    ensure_draw_handler()


def unregister():
    canvas_zoom.unregister()
    end()
    unregister_class(DrawNodeEditorOperator)
