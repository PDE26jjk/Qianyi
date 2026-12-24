"""Transient inspection colours shared by the pattern editor and 3D overlay."""
import numpy as np


def edit_signature(obj):
    """Detect in-place edits as well as replacement meshes between check and click."""
    mesh = obj.data
    pose = obj.qmyi_simulation_props.get_simulation_vertices()
    if pose is None:
        return None
    loops = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loops)
    return (obj.session_uid, mesh.session_uid, hash(loops.tobytes()), hash(pose.tobytes()))


def paint(entries, report, marked):
    """Map global cloth indices without writing mesh attributes or simulation state."""
    colors = {}
    targets = {}
    ids = np.asarray(marked, dtype=np.int64)
    offset = 0
    for entry in entries:
        if entry['object_type'] != 0:
            break
        obj = entry['obj']
        count = len(entry['vertices']) // 3
        if len(obj.data.vertices) != count:
            raise ValueError("Mesh changed, check intersections again")
        local = ids[(ids >= offset) & (ids < offset + count)] - offset
        if local.size:
            targets[obj.name] = (local.astype(np.int32), edit_signature(obj))
        rgba = np.empty((count, 4), dtype=np.float32)
        rgba[:] = (.24, .31, .37, 1.)
        rgba[local] = (1., 0., 0., 1.)
        colors[(obj.as_pointer(), obj.data.as_pointer(), count)] = rgba
        offset += count
    if ids.size and (ids.min() < 0 or ids.max() >= offset):
        raise ValueError("Invalid contact vertex indices")
    report['marked_count'] = int(ids.size)
    report['_targets'] = targets
    report['_colors'] = colors
    report['_transforms'] = {
        entry['obj'].as_pointer(): entry['obj'].matrix_world.copy()
        for entry in entries if entry['object_type'] == 0
    }


def snapshot(obj):
    from ..simulation.simulation_manager import simulation_manager
    check = simulation_manager.contact_check
    if not check or '_colors' not in check or obj is None:
        return None
    if check.get('_frame') != simulation_manager.frame_key():
        return None
    if check['_transforms'].get(obj.as_pointer()) != obj.matrix_world:
        return None
    return check['_colors'].get((obj.as_pointer(), obj.data.as_pointer(), len(obj.data.vertices)))


def highlight(context, report, previous):
    q = context.scene.qmyi
    report['_scene'] = context.scene.session_uid
    prior = previous if previous and previous.get('_scene') == report['_scene'] else {}
    report['_display'] = {
        key: prior.get('_display', {}).get(key, default) if getattr(q, key) == 'DEBUG' else getattr(q, key)
        for key, default in (('pattern_display_mode', 'MESH'), ('view3d_vertex_colors', 'OFF'))
    }
    q.pattern_display_mode = 'DEBUG'
    q.view3d_vertex_colors = 'DEBUG'
    _redraw(context)


def exit_debug(context, report):
    q = context.scene.qmyi
    saved = report.get('_display', {}) if report.get('_scene') == context.scene.session_uid else {}
    for key, default in (('pattern_display_mode', 'MESH'), ('view3d_vertex_colors', 'OFF')):
        if getattr(q, key) == 'DEBUG':
            setattr(q, key, saved.get(key, default))
    _redraw(context)


def _redraw(context):
    from ..gizmos.view3d_overlay import invalidate
    invalidate()
    for window in context.window_manager.windows:
        if window.scene == context.scene:
            for area in window.screen.areas:
                if area.type in {'VIEW_3D', 'NODE_EDITOR'}:
                    area.tag_redraw()
