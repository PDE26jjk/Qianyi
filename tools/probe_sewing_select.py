"""Time the frames after selecting seams one after another, in sewing mode.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_sewing_select.py -- --scene path/to/scene.blend

The first selection of a seam is the one that has to build what only a
selected seam shows, so it is measured apart from the ones that follow.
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


def main(scene_path: Path, backend: str):
    addon = import_addon()
    from qmyi.operators.select import update_selection_cache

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
    parts: dict = {}

    def timed(name, function):
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                parts[name] = parts.get(name, 0.0) + (time.perf_counter() - started) * 1000.0
        return wrapper

    manager.snapshot_source.snapshot = timed(
        "source.snapshot", manager.snapshot_source.snapshot)
    manager.plan_builder.build = timed("builder.build", manager.plan_builder.build)
    manager.render_adapter.draw_plans = timed(
        "adapter.draw_plans", manager.render_adapter.draw_plans)
    manager._draw_batched_id = timed("manager._draw_batched_id",
                                     manager._draw_batched_id)
    manager.draw_sewing_points = timed("manager.draw_sewing_points",
                                       manager.draw_sewing_points)
    manager.draw_hover = timed("manager.draw_hover", manager.draw_hover)
    from qmyi.model.pattern import Pattern
    from qmyi.model.sewing import Sewing

    Sewing.update = timed("model.sewing_update", Sewing.update)
    Pattern.update_render_line = timed("model.update_render_line",
                                       Pattern.update_render_line)
    from qmyi.gizmos import render_source
    from qmyi.render_core import builder as builder_module

    render_source._connector_halves = timed("source._connector_halves",
                                            render_source._connector_halves)
    render_source._side_end_points = timed("source._side_end_points",
                                           render_source._side_end_points)
    for name in ("_base_visible", "_base_pick", "_selection_visible",
                 "_dynamic_pick"):
        setattr(builder_module, name, timed(f"builder.{name}",
                                            getattr(builder_module, name)))
    builder_module.PlanBuilder._prepare_all = timed(
        "builder._prepare_all", builder_module.PlanBuilder._prepare_all)
    result = {"backend": backend, "selections": []}

    def redraw(iterations=1):
        timings.clear()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)
        return [round(value, 1) for value in timings]

    try:
        qmyi.edit_mode = "SEWING"
        redraw(3)
        project = area.spaces.active.node_tree
        for index in range(4):
            sewing = project.sewings[index]
            update_selection_cache(project.selected_sewings, sewing.side1,
                                   "SET", True)
            parts.clear()
            frames = redraw(1)
            result["selections"].append({
                "sewing": index, "frames_ms": frames,
                "parts": {key: round(value, 1) for key, value in parts.items()},
            })
            update_selection_cache(project.selected_sewings, sewing.side1,
                                   "SUBTRACT", True)
            redraw(1)
    except Exception:
        result["error"] = traceback.format_exc(limit=4)
    finally:
        print("@@ sewing-select", json.dumps(result), flush=True)
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--backend", default="batched")
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve(), values.backend)
