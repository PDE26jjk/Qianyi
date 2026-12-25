"""Animation transport and a compact strip in the Blender Timeline."""
import bpy

from ...simulation.animation_tracks import CACHE_ERRORS
from ...simulation.simulation_manager import simulation_manager as manager


class QY_OT_resume_cache(bpy.types.Operator):
    bl_idname = "qmyi.resume_cache"
    bl_label = "Resume from Frame"
    bl_description = "Restore the last checkpoint, replay to this frame and record from the next frame"

    def execute(self, context):
        try:
            manager.resume_cache(context.scene)
        except CACHE_ERRORS as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class QY_OT_clear_cache(bpy.types.Operator):
    bl_idname = "qmyi.clear_cache"
    bl_label = "Clear Recorded Frames"
    bl_description = "Permanently delete these cached frames from the selected storage"
    after: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        try:
            manager.clear_animation_cache(context.scene.frame_current if self.after else None)
        except CACHE_ERRORS as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        for area in context.screen.areas if context.screen else ():  # Refresh all visible timelines.
            area.tag_redraw()
        return {'FINISHED'}


classes = (QY_OT_resume_cache, QY_OT_clear_cache)


def draw_controls(layout, context):
    scene = context.scene
    controls = scene.qmyi.simulation
    box = layout.box()
    row = box.row(align=True)
    row.prop(controls, "record_frame_cache", text="Record")
    storage = row.row(align=True)
    storage.enabled = not manager.running and not controls.play_frame_cache
    storage.prop(controls, "disk_frame_cache")
    if controls.record_frame_cache:
        box.prop(controls, "checkpoint_interval")
    if manager.cache_notice:
        box.label(text=manager.cache_notice, icon="INFO", translate=False)
    try:
        store = manager.track(scene, create=False)
        bands = manager.visible_bands(store) if store and store.index else ()
    except CACHE_ERRORS as error:
        box.label(text=str(error), icon="ERROR", translate=False)
        return
    if not store or not store.index:
        box.label(text="No cached frames")
        return
    size = store.path.stat().st_size if store.path and store.path.is_file() else store.size
    box.label(text=f"{len(store.index)}  /  {size/1048576:.2f} MiB",
              icon='DISK_DRIVE' if store.path else 'MEMORY')
    for a, b, stale in bands[:4]:  # Show the compact summary, the timeline shows every range.
        row = box.row(align=True)
        row.label(text=f"{a} – {b}", icon='ERROR' if stale else 'CHECKMARK')
        if stale:
            row.label(text="Mesh changed" if stale == 2 else "Stale continuation")
    if len(bands) > 4:
        box.label(text=f"+ {len(bands)-4} …")
    box.prop(controls, "play_frame_cache", toggle=True)
    tools = box.column(align=True)
    tools.enabled = not manager.running
    resume = tools.row()
    try:
        anchor = store.restart_frame(scene.frame_current)
        if any(a <= scene.frame_current <= b and flag == 2 for a, b, flag in bands):
            resume.enabled = False
    except ValueError:
        resume.enabled = False
    else:
        resume.label(text=f"{anchor} → {scene.frame_current}", icon='REC')
    resume.operator("qmyi.resume_cache", text="Resume", icon="PLAY")
    row = tools.row(align=True)
    row.enabled = not controls.play_frame_cache
    row.operator("qmyi.clear_cache", text="Clear After").after = True
    row.operator("qmyi.clear_cache", text="Clear All").after = False


_handle = None


def _draw_strip():
    ctx = bpy.context
    if ctx.area.ui_type != 'TIMELINE' or not ctx.scene.qmyi.simulation_data:
        return
    try:
        store = manager.track(ctx.scene, create=False)
        bands = manager.visible_bands(store) if store and store.index else ()
    except CACHE_ERRORS:
        return
    if not store or not store.index:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader

    region = ctx.region
    view = region.view2d
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    scale = ctx.preferences.system.ui_scale
    for stale, color in ((False, (.05, .65, .55, 1.)), (True, (.95, .36, .09, 1.)),
                         (2, (.84, .15, .24, 1.))):
        coords = []
        for a, b, flag in bands:  # Project each range through Blender's current timeline view.
            if flag != stale:
                continue
            left = view.view_to_region(a-.5, 0., clip=False)[0]
            right = view.view_to_region(b+.5, 0., clip=False)[0]
            if right < 0 or left >= region.width:
                continue
            x, y = max(0, left), min(region.width, max(left+1, right))
            lo, hi = 14*scale, 18*scale
            coords.extend(((x, lo), (y, lo), (y, hi), (x, lo), (y, hi), (x, hi)))
        if coords:
            shader.bind()
            shader.uniform_float("color", color)
            batch_for_shader(shader, 'TRIS', {"pos": coords}).draw(shader)


def setup(enable):
    global _handle
    if bpy.app.background:
        return
    space = bpy.types.SpaceDopeSheetEditor
    if enable and _handle is None:
        _handle = space.draw_handler_add(_draw_strip, (), 'WINDOW', 'POST_PIXEL')
    elif not enable and _handle is not None:
        space.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
