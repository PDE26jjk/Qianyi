"""Hover a seam, delete it the way the editor does, and redraw.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_delete_hover.py -- --scene path/to/scene.blend

A deleted seam frees the memory its sides point at, and the editor still holds
a wrapper for the one the pointer was over. Reading it takes Blender down from
C, so this runs the real removal and then draws.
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
    area = next(item for item in window.screen.areas if item.type == "NODE_EDITOR")
    region = next(item for item in area.regions if item.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    manager.set_batched_renderer(True)
    result = {}

    def redraw(iterations=2):
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)

    try:
        qmyi.edit_mode = "SEWING"
        redraw(3)
        project = area.spaces.active.node_tree
        plan = manager.last_render_plan
        layer = next(item for item in plan.pick.layers if item.name == "id_sewing")
        location = None
        for segment in layer.indices[:400]:  # find a seam the pointer can reach
            point = layer.positions[segment].mean(axis=0)
            candidate = region.view2d.view_to_region(float(point[0]), float(point[1]),
                                                     clip=False)
            picked = manager.refresh_pick(bpy.context, candidate)
            if (picked is not None and manager.hover_pick is not None
                    and manager.hover_pick[1] == "sewing_side"):
                location = candidate
                break
        if location is None:
            raise AssertionError("no seam side could be hovered")
        side = manager.hover_pick[2]
        sewing = side.sewing
        result["hovered_side_uuid"] = int(side.global_uuid)
        result["hover_held_before"] = manager.hover_pick is not None

        # What the delete operator does: the identities go first, then the seam.
        index = next(i for i, candidate in enumerate(project.sewings)
                     if candidate == sewing)
        sewing.forget_identity()
        project.sewings.remove(index)
        project.refresh_collection_uuid(project.sewings)
        result["sewings_after"] = len(project.sewings)

        redraw(2)
        result["hover_held_after"] = manager.hover_pick is not None
        result["hover_object_after"] = qmyi.hover_object is not None
        result["redraw_ok"] = True
    except Exception:
        result["error"] = traceback.format_exc(limit=5)
    finally:
        print("@@ delete-hover", json.dumps(result), flush=True)
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
