"""Transient inspection colours shared by the pattern editor and 3D overlay."""
import numpy as np


def paint(entries, report, marked):
    """Map global cloth indices without writing mesh attributes or simulation state."""
    colors = {}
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
        rgba = np.empty((count, 4), dtype=np.float32)
        rgba[:] = (.24, .31, .37, 1.)
        rgba[local] = (1., 0., 0., 1.)
        colors[(obj.as_pointer(), obj.data.as_pointer(), count)] = rgba
        offset += count
    if ids.size and (ids.min() < 0 or ids.max() >= offset):
        raise ValueError("Invalid contact vertex indices")
    report['marked_count'] = int(ids.size)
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


def highlight(context):
    from ..gizmos.view3d_overlay import invalidate
    q = context.scene.qmyi
    q.pattern_display_mode = 'DEBUG'
    q.view3d_vertex_colors = 'DEBUG'
    invalidate()
    for window in context.window_manager.windows:
        if window.scene == context.scene:
            for area in window.screen.areas:
                if area.type in {'VIEW_3D', 'NODE_EDITOR'}:
                    area.tag_redraw()
