"""Time the frame after one undo, on both render paths.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_undo_frame.py -- --scene path/to/scene.blend

An undo replaces the wrappers and the session data, so the frame after it is
the most expensive one the editor draws. The process always quits, whatever
the undo does.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from pathlib import Path

import bpy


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


def main(scene_path: Path):
    addon = import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == "NODE_EDITOR")
    region = next(region for region in area.regions if region.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    timings: list[float] = []
    original_draw = manager.draw

    def timed_draw(context):
        started = time.perf_counter()
        original_draw(context)
        timings.append((time.perf_counter() - started) * 1000.0)

    manager.draw = timed_draw
    results = {}

    def redraw(iterations=1):
        timings.clear()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)
        return list(timings)

    try:
        qmyi.edit_mode = "EDGE"
        for backend in ("legacy", "batched"):
            manager.set_batched_renderer(backend == "batched")
            try:
                redraw(3)
                tree = area.spaces.active.node_tree
                vertex = tree.patterns[0].vertices[0]
                original = tuple(vertex.co)
                vertex.co = (original[0] + 5.0, original[1])
                tree.patterns[0].mark_geometry_changed()
                with bpy.context.temp_override(window=window, area=area,
                                               region=region):
                    bpy.ops.ed.undo_push()
                    bpy.ops.ed.undo()
                after_undo = redraw(1)
                steady = redraw(1)
                results[backend] = {
                    "first_frame_ms": round(after_undo[0], 2) if after_undo else None,
                    "steady_frame_ms": round(steady[0], 2) if steady else None,
                    "restored": tuple(area.spaces.active.node_tree
                                      .patterns[0].vertices[0].co) == original,
                }
            except Exception:
                results[backend] = {"error": traceback.format_exc(limit=4)}
    finally:
        print("@@ undo-frame", json.dumps(results), flush=True)
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
