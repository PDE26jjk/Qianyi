"""Check deletion and reselection in Blender without opening an external file.

blender -b --factory-startup --python-exit-code 1 --python tools/probe_pattern_deletion.py
"""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_probe_scene as fixture


def select(collection, item):
    from qmyi.operators.select import update_selection_cache
    update_selection_cache(collection, item, "EXTEND", False)


def identities(sketch):
    edges = sketch.all_edges()
    records = [sketch, *sketch.vertices, *sketch.internal_lines, *edges]
    for edge in edges:  # Both kinds of control points can be selected.
        records.extend(edge.handles)
        records.extend(edge.spline_points)
    return {item.global_uuid for item in records} - {-1}


def check():
    from qmyi import global_data as cache
    from qmyi.model.model_data import refresh_all_uuids
    from qmyi.operators.select import _clear_selection

    project = fixture.build_fixture()
    refresh_all_uuids()
    scene = bpy.context.scene
    front, other, back, copy = project.patterns
    project.set_active_pattern(copy)
    copy_id = copy.global_uuid
    shared_ids = identities(front.sketch)
    gone = identities(back.sketch) | {back.global_uuid}
    for seam in project.sewings:  # The generated seams both touch the back.
        gone.add(seam.global_uuid)
        gone.update(side.global_uuid for side in seam.sides)
    select(project.selected_patterns, back)
    select(project.selected_edges, back.edges[0])
    select(project.selected_edges, front.edges[0])
    select(project.selected_vertices, back.vertices[0])
    select(project.selected_sewings, project.sewings[0].side1)
    scene.qmyi.set_hover_object(back)
    project.remove_patterns([back])

    # Never dereference a removed RNA wrapper, even to check its UUID.
    assert gone.isdisjoint(cache.uuid2obj)
    assert gone.isdisjoint(cache.parent_place)
    assert gone.isdisjoint(cache.parent_uuid2obj)
    assert not project.selected_patterns and not project.selected_vertices
    assert not project.selected_sewings and scene.qmyi.hover_object is None
    assert project.active_pattern.global_uuid == copy_id
    assert project.get_selected_objects_by_mode("EDGE", strict=False) == [project.patterns[0].edges[0]]
    for i in (1, 0):  # Two consecutive replacement clicks after deletion.
        _clear_selection(project.selected_patterns)
        select(project.selected_patterns, project.patterns[i])
        assert project.get_selected_objects_by_mode("PATTERN", strict=False) == [project.patterns[i]]

    project.remove_patterns([project.patterns[0]])
    assert shared_ids.issubset(cache.uuid2obj)
    assert project.active_pattern.sketch.owner_uuid == copy_id
    assert len(project.selected_edges) == 1
    project.remove_patterns(list(project.patterns))
    assert not project.patterns and not project.sketches
    assert not project.selected_edges and not project.selected_patterns
    assert shared_ids.isdisjoint(cache.uuid2obj)
    assert project.active_pattern is None and project.active_pattern_index == 0
    print("Pattern deletion checks passed", flush=True)


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use an empty background session")
    addon = fixture.import_addon(fixture.ADDON_PATH, "qmyi")
    addon.register()
    check()
