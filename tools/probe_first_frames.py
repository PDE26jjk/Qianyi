"""Time the first frame of a session and the first frame of each mode.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_first_frames.py -- \
        --scene path/to/scene.blend --backend legacy|batched

The first frame is the one that pays for everything the model has not built
yet, so it says where a session's first seconds go. The model calls the
batched source makes are timed separately.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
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
    from qmyi.gizmos import render_source, sewing_renderer, temp_draw_manager
    from qmyi.model import sewing, sewing_geometry
    from qmyi.model.pattern import Pattern
    from qmyi.model.sewing import Sewing

    totals: dict = {}

    def timed(name, function):
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                totals[name] = totals.get(name, 0.0) + (time.perf_counter() - started) * 1000.0
        return wrapper

    render_source._pattern_geometry = timed("source._pattern_geometry",
                                            render_source._pattern_geometry)
    render_source._mesh_fill = timed("source._mesh_fill", render_source._mesh_fill)
    render_source._sewing_geometry = timed("source._sewing_geometry",
                                           render_source._sewing_geometry)
    sewing_geometry.run_points = timed("model.run_points", sewing_geometry.run_points)
    Sewing.update = timed("model.sewing_update", Sewing.update)
    sewing.calc_sewing_side_render_points = timed(
        "model.calc_sewing_side_render_points",
        sewing.calc_sewing_side_render_points)
    sewing_renderer.stitch_connector_points = timed(
        "renderer.stitch_connector_points",
        sewing_renderer.stitch_connector_points)
    sewing_renderer.SewingRenderer.update_batch_edges = timed(
        "renderer.update_batch_edges",
        sewing_renderer.SewingRenderer.update_batch_edges)
    temp_draw_manager.TempDrawManager.draw_sewing_points = timed(
        "manager.draw_sewing_points",
        temp_draw_manager.TempDrawManager.draw_sewing_points)
    for name in ("initialize", "update_render_line", "update_render_vertex",
                 "update_render_spline_point"):
        setattr(Pattern, name, timed(f"model.{name}", getattr(Pattern, name)))

    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(item for item in window.screen.areas if item.type == "NODE_EDITOR")
    region = next(item for item in area.regions if item.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    manager.set_batched_renderer(backend == "batched")

    frames = {}

    def first_frame(label):
        totals.clear()
        started = time.perf_counter()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        frames[label] = {
            "frame_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "parts": {key: round(value, 1) for key, value in totals.items()},
        }

    first_frame("open")
    for mode in ("EDGE", "SEWING"):
        qmyi.edit_mode = mode
        first_frame(f"first_{mode}")
    qmyi.edit_mode = "PATTERN"
    first_frame("back_to_PATTERN")

    print("@@ first-frames", json.dumps({"backend": backend, "frames": frames}),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--backend", default="batched")
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    try:
        main(Path(values.scene).resolve(), values.backend)
    finally:
        bpy.ops.wm.quit_blender()
