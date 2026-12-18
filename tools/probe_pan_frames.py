"""Time whole editor frames while the view moves, on both render paths.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_pan_frames.py -- --scene path/to/scene.blend

A frame here is the window's own redraw, start to swap, so the number is what
a viewer moving the view feels. The baseline is the same window with the
editor's draw callback removed, which is what the rest of the window costs.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
import time
from pathlib import Path

import bpy


REPO = Path(__file__).resolve().parents[1]
STEPS = 20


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
    manager = addon.global_data.temp_draw_manager
    draw_ms: list[float] = []
    original_draw = manager.draw

    def timed_draw(context):
        started = time.perf_counter()
        original_draw(context)
        draw_ms.append((time.perf_counter() - started) * 1000.0)

    manager.draw = timed_draw
    results = {}

    with bpy.context.temp_override(window=window, area=area, region=region):
        def measure(label):
            for _ in range(3):  # warm up: the first frame builds everything
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            frames = []
            draws = []
            for step in range(STEPS):
                delta = 6 if step % 2 == 0 else -6
                with bpy.context.temp_override(window=window, area=area, region=region):
                    bpy.ops.view2d.zoom(deltax=delta, deltay=delta,
                                        use_cursor_init=False)
                draw_ms.clear()
                started = time.perf_counter()
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
                frames.append((time.perf_counter() - started) * 1000.0)
                draws.extend(draw_ms)
            results[label] = {
                "frame_median_ms": round(statistics.median(frames), 2),
                "frame_max_ms": round(max(frames), 2),
                # Every frame's draw, not only the last one's.
                "draw_median_ms": (round(statistics.median(draws), 2)
                                   if draws else None),
            }

        addon.draw_editor.end()
        measure("baseline")
        addon.draw_editor.ensure_draw_handler()

        for backend in ("legacy", "batched"):
            manager.set_batched_renderer(backend == "batched")
            for mode in ("PATTERN", "EDGE", "SEWING"):
                scene.qmyi.edit_mode = mode
                measure(f"{backend}_{mode}")

    print("@@ pan-frames", json.dumps(results), flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
