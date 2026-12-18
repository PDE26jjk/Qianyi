"""Capture the pattern editor through its own draw callback, on both paths.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_editor_parity.py -- \
        --scene path/to/scene.blend --out path/to/output

The frames are produced by the window's own redraw, never by calling
manager.draw from a script: outside the draw callback the projection is
whatever the context happens to hold, so a frame captured that way shows the
editor somewhere it is not. manager.draw is only wrapped to time it.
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


def main(scene_path: Path, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    addon = import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == "NODE_EDITOR")
    region = next(region for region in area.regions if region.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    from qmyi.operators.select import update_selection_cache

    def project():
        """The project as it is now: an undo replaces the tree."""
        return area.spaces.active.node_tree

    timings: list[float] = []
    original_draw = manager.draw

    def timed_draw(context):
        started = time.perf_counter()
        original_draw(context)
        timings.append((time.perf_counter() - started) * 1000.0)

    manager.draw = timed_draw

    results: dict = {"scene": str(scene_path), "frames": {}}

    def redraw(iterations: int = 2) -> tuple:
        """The first frame after a change and the steady frame that follows."""
        timings.clear()
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)
        if not timings:
            return -1.0, -1.0
        return timings[0], timings[-1]

    def shot(name: str) -> str:
        path = output / f"{name}.png"
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=str(path))
        return str(path)

    def clear_selection():
        tree = project()
        for collection in (tree.selected_patterns, tree.selected_edges,
                           tree.selected_vertices, tree.selected_sewings):
            for index in range(len(collection) - 1, -1, -1):
                collection.remove(index)
        for pattern in tree.patterns:
            pattern.is_selected = False
            for edge in pattern.edges:
                edge.is_selected = False
                for point in (*edge.handles, *edge.spline_points):
                    point.is_selected = False
            for vertex in pattern.vertices:
                vertex.is_selected = False
        for sewing in tree.sewings:
            sewing.side1.is_selected = False
            sewing.side2.is_selected = False

    def select_edge_and_vertex():
        tree = project()
        pattern = tree.patterns[0]
        update_selection_cache(tree.selected_edges, pattern.edges[0], "SET", True)
        update_selection_cache(tree.selected_vertices, pattern.vertices[0], "SET", True)

    def select_pattern():
        tree = project()
        update_selection_cache(tree.selected_patterns, tree.patterns[0], "SET", True)

    def select_sewing():
        tree = project()
        update_selection_cache(tree.selected_sewings, tree.sewings[0].side1,
                               "SET", True)

    try:
        for backend in ("legacy", "batched"):
            manager.set_batched_renderer(backend == "batched")
            for mode in ("PATTERN", "EDGE", "SEWING"):
                qmyi.edit_mode = mode
                try:
                    clear_selection()
                    redraw(3)
                    steady = redraw(2)
                    results["frames"][f"{backend}_{mode}_idle"] = {
                        "first_ms": steady[0], "steady_ms": steady[1],
                        "shot": shot(f"{backend}_{mode.lower()}_idle"),
                    }

                    # A view change is what the editor has to stay fluid
                    # through, and it must not rebuild the plan.
                    plan_before = manager.last_render_plan
                    with bpy.context.temp_override(window=window, area=area,
                                                   region=region):
                        bpy.ops.view2d.zoom(deltax=40, deltay=40,
                                            use_cursor_init=False)
                    panned = redraw(2)
                    plan_reused = manager.last_render_plan is plan_before
                    with bpy.context.temp_override(window=window, area=area,
                                                   region=region):
                        bpy.ops.view2d.zoom(deltax=-40, deltay=-40,
                                            use_cursor_init=False)
                    results["frames"][f"{backend}_{mode}_pan"] = {
                        "first_ms": panned[0], "steady_ms": panned[1],
                        "plan_reused": plan_reused,
                    }

                    # A click: the selection changes and the frame follows.
                    clear_selection()
                    redraw(2)
                    if mode == "PATTERN":
                        select_pattern()
                    elif mode == "EDGE":
                        select_edge_and_vertex()
                    else:
                        select_sewing()
                    clicked = redraw(2)
                    results["frames"][f"{backend}_{mode}_select"] = {
                        "first_ms": clicked[0], "steady_ms": clicked[1],
                        "shot": shot(f"{backend}_{mode.lower()}_select"),
                    }

                    # An undo: the wrappers and the session data are replaced,
                    # and the next frame has to rebuild from the model.
                    tree = project()
                    vertex = tree.patterns[0].vertices[0]
                    original = tuple(vertex.co)
                    vertex.co = (original[0] + 5.0, original[1])
                    tree.patterns[0].mark_geometry_changed()
                    with bpy.context.temp_override(window=window, area=area,
                                                   region=region):
                        bpy.ops.ed.undo_push()
                        bpy.ops.ed.undo()
                    # An undo replaces the wrappers, so nothing is held across it.
                    window = bpy.context.window_manager.windows[0]
                    area = next(item for item in window.screen.areas
                                if item.type == "NODE_EDITOR")
                    region = next(item for item in area.regions
                                  if item.type == "WINDOW")
                    scene = bpy.context.scene
                    qmyi = scene.qmyi
                    undone = redraw(2)
                    results["frames"][f"{backend}_{mode}_undo"] = {
                        "first_ms": undone[0], "steady_ms": undone[1],
                        "restored": tuple(project().patterns[0].vertices[0].co)
                        == original,
                    }
                except Exception:
                    results["frames"][f"{backend}_{mode}_error"] = \
                        traceback.format_exc(limit=4)
    finally:
        (output / "results.json").write_text(json.dumps(results, indent=2),
                                            encoding="utf-8")
        print("@@ editor-parity", json.dumps(results), flush=True)
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve(), Path(values.out).resolve())
