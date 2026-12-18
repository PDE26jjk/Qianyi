"""Split a sewn spline edge with the real add-vertex operator and check it.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_add_vertex.py -- --scene path/to/scene.blend

Two things have to survive the split: the curves the two pieces are drawn
from, and the stretch of the seam that ran along the edge.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import numpy as np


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


def seam_length(sewings):
    """The stretch these seams are drawn over, in mm."""
    from qmyi.model.sewing import calc_sewing_side_render_points

    total = 0.0
    for sewing in sewings:
        for side in sewing.sides:
            try:
                polylines = calc_sewing_side_render_points(side)
            except ValueError:
                continue
            for points in polylines:
                array = np.asarray(points, dtype=np.float64)
                if len(array) >= 2:
                    total += float(
                        np.linalg.norm(np.diff(array[:, :2], axis=0), axis=1).sum())
    return total


def main(scene_path: Path):
    addon = import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(item for item in window.screen.areas if item.type == "NODE_EDITOR")
    region = next(item for item in area.regions if item.type == "WINDOW")
    scene = bpy.context.scene
    qmyi = scene.qmyi
    manager = addon.global_data.temp_draw_manager
    result = {}

    def redraw(iterations=2):
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=iterations)

    try:
        qmyi.edit_mode = "EDGE"
        qmyi.edit_sub_mode = "ADD_VERTEX"
        redraw(3)
        project = area.spaces.active.node_tree

        # A spline edge that a seam runs along: the split has to keep both the
        # curves and the seam's stretch.
        sewn = {int(span.line1_uuid) for sewing in project.sewings
                for side in sewing.sides for span in side.spans}
        sewn |= {int(span.line2_uuid) for sewing in project.sewings
                 for side in sewing.sides for span in side.spans}
        chosen = None
        for pattern in project.patterns:
            for edge in pattern.edges:
                if len(edge.spline_points) >= 2 and int(edge.global_uuid) in sewn:
                    chosen = (pattern, edge)
                    break
            if chosen:
                break
        if chosen is None:
            raise AssertionError("no sewn spline edge in this scene")
        pattern, edge = chosen
        edge_uuid = int(edge.global_uuid)
        points = np.asarray(edge.render_points, dtype=np.float64)
        middle = points[len(points) // 2]
        view_point = pattern.pattern_to_view_pos(middle)
        # The seams that run along this edge: only their stretch is compared.
        affected = [sewing for sewing in project.sewings
                    for side in sewing.sides for span in side.spans
                    if int(span.line1_uuid) == edge_uuid
                    or int(span.line2_uuid) == edge_uuid]
        affected = list({id(sewing): sewing for sewing in affected}.values())
        result["edge_uuid"] = edge_uuid
        result["affected_seams"] = len(affected)
        result["spline_points_before"] = len(edge.spline_points)
        result["samples_before"] = int(len(points))
        result["seam_length_before"] = round(seam_length(affected), 4)

        project.query_point = (float(view_point[0]), float(view_point[1]))
        # The snap the tool's poll asks for: the same read its invoke makes.
        project.get_nearest_point_data()
        with bpy.context.temp_override(window=window, area=area, region=region):
            outcome = getattr(bpy.ops.qmyi, "2d_add_vertex")('INVOKE_DEFAULT')
        result["operator"] = str(outcome)

        redraw(2)
        # The two pieces the split left behind, read after the editor drew
        # them: what a frame shows is what is measured.
        chain = pattern.edges
        index = next(i for i, candidate in enumerate(chain)
                     if int(candidate.global_uuid) == edge_uuid)
        result["piece_samples"] = [int(len(chain[index + offset].render_points))
                                   for offset in (0, 1)]
        result["piece_spline_points"] = [len(chain[index + offset].spline_points)
                                         for offset in (0, 1)]
        result["piece_stale"] = [bool(chain[index + offset].need_update_points)
                                 for offset in (0, 1)]
        result["seam_length_after"] = round(seam_length(affected), 4)
        result["redraw_ok"] = True
    except Exception:
        result["error"] = traceback.format_exc(limit=6)
    finally:
        print("@@ add-vertex", json.dumps(result), flush=True)
        bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
