"""Time a box that selects everything, after a mode switch and an undo.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_box_select_all.py -- \
        --scene path/to/scene.blend --backend legacy|batched

An undo replaces the wrappers and the session data, and a box over the whole
region selects every point there is: together they are what a per-point lookup
cannot afford.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector


REPO = Path(__file__).resolve().parents[1]


def import_addon():
    addon_path = REPO / "Qianyi"
    spec = importlib.util.spec_from_file_location(
        "qmyi", addon_path / "__init__.py",
        submodule_search_locations=[str(addon_path)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["qmyi"] = module
    spec.loader.exec_module(module)
    module.register()
    return module


def main(scene_path: Path, backend: str):
    addon = import_addon()
    from qmyi.operators.select_box import NODE_OT_qmyi_select_box

    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(item for item in window.screen.areas if item.type == "NODE_EDITOR")
    region = next(item for item in area.regions if item.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    manager.set_batched_renderer(backend == "batched")
    timings: list[float] = []
    original_draw = manager.draw

    def timed_draw(context):
        started = time.perf_counter()
        original_draw(context)
        timings.append((time.perf_counter() - started) * 1000.0)

    manager.draw = timed_draw
    result = {}

    def redraw(iterations=1):
        timings.clear()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)
        return list(timings)

    try:
        qmyi.edit_mode = "EDGE"
        redraw(3)

        tree = area.spaces.active.node_tree
        vertex = tree.patterns[0].vertices[0]
        original = tuple(vertex.co)
        vertex.co = (original[0] + 5.0, original[1])
        tree.patterns[0].mark_geometry_changed()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.ed.undo_push()
            bpy.ops.ed.undo()
        # An undo replaces the wrappers, so nothing is held across it.
        window = bpy.context.window_manager.windows[0]
        area = next(item for item in window.screen.areas if item.type == "NODE_EDITOR")
        region = next(item for item in area.regions if item.type == "WINDOW")
        scene = bpy.context.scene
        qmyi = scene.qmyi
        redraw(2)

        # What a redraw asks of every selected point, right after the undo
        # cleared whatever it had kept.
        tree = area.spaces.active.node_tree
        points = [point for pattern in tree.patterns for edge in pattern.edges
                  for point in (*edge.handles, *edge.spline_points)][:500]
        started = time.perf_counter()
        for point in points:  # loop: one parent per point, as a redraw asks
            point.get_parent()
        parent_ms = (time.perf_counter() - started) * 1000.0

        qmyi.edit_mode = "PATTERN"
        redraw(2)
        qmyi.edit_mode = "EDGE"
        redraw(2)

        box = type("BoxState", (), {})()
        box.mode = "SET"
        box.start_coords = Vector((0.0, 0.0))
        box.end_coords = Vector((float(region.width), float(region.height)))
        test_context = SimpleNamespace(region=region, area=area, scene=scene,
                                       window=window,
                                       space_data=area.spaces.active)
        started = time.perf_counter()
        hit = NODE_OT_qmyi_select_box.main(box, test_context)
        box_ms = (time.perf_counter() - started) * 1000.0
        frames = redraw(2)
        project = area.spaces.active.node_tree
        result = {
            "backend": backend,
            "parent_of_500_ms": round(parent_ms, 1),
            "box_ms": round(box_ms, 1),
            "hit": bool(hit),
            "selected_points": len(project.selected_vertices),
            "selected_edges": len(project.selected_edges),
            "first_frame_ms": round(frames[0], 1) if frames else None,
            "steady_frame_ms": round(frames[-1], 1) if frames else None,
        }
    except Exception:
        result = {"backend": backend, "error": traceback.format_exc(limit=5)}
    finally:
        print("@@ box-select-all", json.dumps(result), flush=True)
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:
            pass
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--backend", default="batched")
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve(), values.backend)
