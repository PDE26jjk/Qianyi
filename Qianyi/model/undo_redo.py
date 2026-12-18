from bpy.app.handlers import persistent
import bpy

from .. import global_data
from .section import Section


@persistent
def on_undo_redo(_scene, _depsgraph=None):
    """Retire references before Blender replaces the data they point to."""
    from ..qyapi.sim import invalidate_after_undo
    from ..gizmos import view3d_overlay

    from .model_data import preserve_renderer_cache

    preserve_renderer_cache()
    invalidate_after_undo()
    Section.link_sections.clear()
    Section.link_run += 1
    manager = global_data.temp_draw_manager
    if manager is not None:
        manager.reset_document()
        manager.tool_owner = ""
        manager.preview_locked = False
        manager.pick_of_id.clear()
        manager.hover_pick = None
        manager.mouse_location = None
        manager.id_texture = None
        manager.last_edit_mode = None
        if manager.silhouette_guide is not None:
            manager.silhouette_guide.signature = None
    view3d_overlay.invalidate()
    global_data.uuid2obj.clear()
    global_data.parent_uuid2obj.clear()
    global_data.temp_data.clear()
    manager = global_data.temp_draw_manager
    if manager is not None:
        # The pass's table and the ids in it are session data: an undo replaces
        # both, so the next pick must not read the buffer the old ones drew.
        manager.id_pass_dirty = True
        manager.last_id_state = None


@persistent
def after_undo_redo(scene, _depsgraph=None):
    """Rebind every project, even when undo originates in a 3D view."""
    from ..registration import refresh_identities_on_load

    refresh_identities_on_load()
    if hasattr(scene, "qmyi"):
        scene.qmyi.clear_temp_data()
        for settings in scene.qmyi.simulation_data:
            for field in ("enable_free_simulation", "simulation_with_animation", "play_frame_cache"):
                if getattr(settings, field):
                    setattr(settings, field, False)
    for window in bpy.context.window_manager.windows:  # Invalidate both views in every window.
        for area in window.screen.areas:
            if area.type in {'NODE_EDITOR', 'VIEW_3D'}:
                area.tag_redraw()


def register():
    bpy.app.handlers.undo_pre.append(on_undo_redo)
    bpy.app.handlers.redo_pre.append(on_undo_redo)
    bpy.app.handlers.undo_post.append(after_undo_redo)
    bpy.app.handlers.redo_post.append(after_undo_redo)


def unregister():
    bpy.app.handlers.undo_pre.remove(on_undo_redo)
    bpy.app.handlers.redo_pre.remove(on_undo_redo)
    bpy.app.handlers.undo_post.remove(after_undo_redo)
    bpy.app.handlers.redo_post.remove(after_undo_redo)
