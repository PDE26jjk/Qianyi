import bpy
from bpy.app.handlers import persistent

from . import global_data
from .utilities.register import module_register_factory

core_modules = [
    "preferences",
    "model",
    "operators",
    "gizmos",
    "ui",
    "draw_editor",
    "debug_draw_3d",
    "workspacetools",
    "vr",
    "m17n",
    "selection_sync",
    # Last: the script surface imports the model and the simulation manager.
    "qyapi"
]

_register_modules, _unregister_modules = module_register_factory(__package__, core_modules)


@persistent
def release_simulation_before_load(_filepath):
    """Detach old RNA references and stop callbacks before replacing a file."""
    from .qyapi.sim import invalidate_after_undo
    from .simulation.simulation_manager import simulation_manager

    invalidate_after_undo()
    global_data.renderer_cache.clear()
    # Unlike an undo in the same document, a file change can give the
    # same object names to entirely different garments.
    simulation_manager.release_tracks()
    simulation_manager.frame_times.clear()


@persistent
def refresh_identities_on_load(_dummy=None):
    """Commit the session identities right after a file is loaded.

    The temp-data cache assigns ``global_idx`` and ``global_uuid`` lazily, and
    Blender refuses that write inside a panel draw or an operator poll. Doing it
    at the first legal moment after the file is open keeps the panels from
    attempting it, which is what crashed a session that drew before anything
    else had touched the project.
    """
    from .model.model_data import (refresh_all_uuids, register_parent,
                                   restore_renderer_cache)
    from .model.sewing_guard import seam_error
    from .model.solver_params import EXPERIMENTAL_SOLVERS

    global_data.uuid2obj.clear()
    global_data.parent_uuid2obj.clear()
    global_data.temp_data.clear()
    refresh_all_uuids()
    restore_renderer_cache()
    manager = global_data.temp_draw_manager
    if manager is not None:
        # A loaded file names its elements afresh, so the buffer the last
        # session drew says nothing about the one that is open now.
        manager.reset_document()
    for scene in bpy.data.scenes:  # The first hover may run in a read-only context.
        solver = scene.qmyi.solver
        # The first experimental build used enum slot 4 for VBDShared.
        # Slot 2 now selects the current implementation on either build.
        if "VBDShared" in EXPERIMENTAL_SOLVERS and solver.get("solver_name") == 4:
            solver.solver_name = "VBDShared"
        scene.qmyi.get_temp_data()
    # Materialize session slots before any read-only drawing or picking callback.
    for obj in tuple(global_data.uuid2obj.values()):  # One restored RNA object per slot.
        obj.get_temp_data()
    for tree in bpy.data.node_groups:
        if tree.bl_idname != "QianyiNodeTree":
            continue
        tree.get_temp_data()
        # The owner is already known while walking a restored document. Let
        # the first draw and stitch walk use the same cache as newly drawn
        # elements instead of resolving an RNA path for every edge.
        for sketch in tree.sketches:
            sketch.get_temp_data()
            for vertex in sketch.vertices:
                sketch.own(vertex)
            for chain in (sketch, *sketch.internal_lines):
                if chain != sketch:
                    sketch.own(chain)
                for edge in chain.edges:
                    sketch.own(edge)
                    register_parent(edge, chain)
                    for point in (*edge.handles, *edge.spline_points):
                        sketch.own(point)
                        register_parent(point, edge)
        for pattern in tree.patterns:  # Restore owners before a draw needs them.
            if pattern.sketch is not None and pattern.sketch.owner is None:
                pattern.sketch.owner = pattern
        for seam in tree.sewings:  # A saved sewing may not have been displayed yet.
            seam.get_temp_data()
            for side in seam.sides:
                side.get_temp_data()
                side.sewing = seam
            if len(seam.sides) == 2 and any(not side.spans for side in seam.sides):
                seam.stitch_error = seam_error(seam)
                for side in seam.sides:  # Restore the warning without sampling geometry.
                    if side.pattern is not None:
                        side.pattern.sewing_error = seam.stitch_error
                        side.pattern.mesh_error = seam.stitch_error


def _restore_open_projects():
    # Re-enabling the extension does not emit load_post for the current file.
    if any(t.bl_idname == "QianyiNodeTree" for t in bpy.data.node_groups):
        refresh_identities_on_load()


def register_full():
    if bpy.app.background:
        # A background session has no viewport, and Blender refuses to create
        # GPU shaders in it ("GPU functions for drawing are not available in
        # background mode"). Keep every renderer construction off the data path
        # so a script can load a scene and capture it headless.
        global_data.renderers_enabled = False
    _register_modules()
    from .model import _pin_validation
    _pin_validation.initialize()
    from .project_library import save_handlers
    save_handlers(True)
    if release_simulation_before_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(release_simulation_before_load)
    if refresh_identities_on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(refresh_identities_on_load)
    if hasattr(bpy.data, "node_groups"):
        _restore_open_projects()
    elif not bpy.app.timers.is_registered(_restore_open_projects):
        # Blender restricts data access while enabling an add-on from Preferences.
        bpy.app.timers.register(_restore_open_projects)


def unregister_full():
    from .simulation.simulation_manager import simulation_manager
    simulation_manager.release_tracks()
    if bpy.app.timers.is_registered(_restore_open_projects):
        bpy.app.timers.unregister(_restore_open_projects)
    # GPU batches kept for an undo can only be released while Blender is still
    # tearing down its registered add-on state.
    global_data.renderer_cache.clear()
    global_data.parent_uuid2obj.clear()
    global_data.parent_place.clear()
    if release_simulation_before_load in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(release_simulation_before_load)
    if refresh_identities_on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(refresh_identities_on_load)
    from .project_library import save_handlers
    save_handlers(False)
    _unregister_modules()
