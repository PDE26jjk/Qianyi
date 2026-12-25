"""Exercise a real screen-coordinate pick against the batched ID pass.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_batched_pick.py -- \
        --scene path/to/scene.blend --out path/to/output

The pick is read from the ID pass the window's last draw made, at a screen
position computed from the plan: a vertex, a box selection, the pattern field
in every display mode, a seam side and a seam end.
"""

from __future__ import annotations

import argparse
import json
import sys
from types import SimpleNamespace
from pathlib import Path

import bpy
from mathutils import Vector


REPO = Path(__file__).resolve().parents[1]


def import_addon():
    import importlib.util
    addon_path = REPO / "Qianyi"
    spec = importlib.util.spec_from_file_location(
        "qmyi", addon_path / "__init__.py",
        submodule_search_locations=[str(addon_path)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["qmyi"] = module
    spec.loader.exec_module(module)
    module.register()


def main(scene_path: Path, output: Path, zoom_steps=0):
    output.mkdir(parents=True, exist_ok=True)
    import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == "NODE_EDITOR")
    region = next(region for region in area.regions if region.type == "WINDOW")
    scene = bpy.context.scene
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    from qmyi.operators.select_box import NODE_OT_qmyi_select_box
    # The probe is about the batched path, whatever the session's default is.
    manager.set_batched_renderer(True)
    from qmyi.utilities.canvas_zoom import canvas_point, magnify, screen_point
    anchor = (region.width // 2 + 12, region.height // 2 - 8)
    before = canvas_point(region, *anchor)
    for _ in range(zoom_steps):  # Apply consecutive viewport events at the same cursor.
        magnify(region, *anchor, 1)
    assert max(abs(a-b) for a, b in zip(before, canvas_point(region, *anchor))) < 1.e-5
    scene.qmyi.edit_mode = "EDGE"
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        plan = manager.last_render_plan
        if plan is None:
            raise AssertionError("draw callback did not build a batched plan")
        layer = next(layer for layer in plan.pick.layers if layer.name == "id_edge")
        x, y = layer.positions[0]
        location = screen_point(region, float(x), float(y), clip=False)
        picked = manager.refresh_pick(bpy.context, location)
        if picked is None:
            raise AssertionError(f"screen pick missed logical target at {location}")
        result = {
            "location": [float(location[0]), float(location[1])],
            "picked_type": type(picked).__name__,
            "picked_uuid": int(picked.global_uuid),
            "picked_kind": manager.hover_pick[1] if manager.hover_pick else None,
            "edge_layer_id": int(layer.pick_ids[0]),
        }
        if result["picked_kind"] != "vertex":
            raise AssertionError(f"unexpected canonical pick priority: {result}")
        box = type("BoxState", (), {})()
        box.mode = "SET"
        box.start_coords = Vector((location[0] - 10, location[1] - 10))
        box.end_coords = Vector((location[0] + 10, location[1] + 10))
        test_context = SimpleNamespace(region=region, area=area,
                                       scene=scene, window=window,
                                       space_data=area.spaces.active)
        if not NODE_OT_qmyi_select_box.main(box, test_context):
            raise AssertionError("batched ID box selection returned no hits")
        project = area.spaces.active.node_tree
        if not project.selected_vertices:
            raise AssertionError("batched ID box selection selected no vertex")
        result["box_selected_vertices"] = len(project.selected_vertices)

        scene.qmyi.edit_mode = "PATTERN"
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        pattern_plan = manager.last_render_plan
        fill_layer = next(layer for layer in pattern_plan.pick.layers
                          if layer.name == "id_pattern_fill")
        triangle = fill_layer.indices[0]
        fill_point = fill_layer.positions[triangle].mean(axis=0)
        fill_location = screen_point(region, float(fill_point[0]),
                                                      float(fill_point[1]), clip=False)
        pattern_picked = manager.refresh_pick(bpy.context, fill_location)
        # The pattern field is picked by the pattern's own uuid, so the read
        # resolves through the identity map: the hover is the pattern and no
        # pick entry stands for it, which is what the editor's own pass does.
        if (pattern_picked is None or type(pattern_picked).__name__ != "Pattern"
                or manager.hover_pick is not None):
            raise AssertionError(
                f"Pattern-mode batched fill pick failed: {pattern_picked!r} "
                f"hover={manager.hover_pick}")
        result["pattern_picked_uuid"] = int(pattern_picked.global_uuid)

        # The pattern field is picked in every display mode, not only where
        # the solid fill is drawn: the mesh it is picked through is read
        # whatever the mode is.
        display_mode = scene.qmyi.pattern_display_mode
        for mode in ("MESH", "STRESS", "DEBUG"):
            scene.qmyi.pattern_display_mode = mode
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
            mode_plan = manager.last_render_plan
            mode_fill = next((layer for layer in mode_plan.pick.layers
                              if layer.name == "id_pattern_fill"), None)
            if mode_fill is None or not len(mode_fill.positions):
                raise AssertionError(f"{mode} display mode left the field unpickable")
            triangle = mode_fill.indices[0]
            mode_point = mode_fill.positions[triangle].mean(axis=0)
            mode_location = screen_point(region, float(mode_point[0]),
                                                         float(mode_point[1]),
                                                         clip=False)
            mode_picked = manager.refresh_pick(bpy.context, mode_location)
            if (mode_picked is None
                    or type(mode_picked).__name__ != "Pattern"):
                raise AssertionError(f"{mode} display mode pick failed: "
                                     f"{mode_picked!r}")
        result["pattern_pick_display_modes"] = ["MESH", "STRESS", "DEBUG"]
        scene.qmyi.pattern_display_mode = display_mode

        scene.qmyi.edit_mode = "SEWING"
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        sewing_plan = manager.last_render_plan
        sewing_layer = next(layer for layer in sewing_plan.pick.layers
                            if layer.name == "id_sewing")
        for sewing_segment in sewing_layer.indices[:100]:  # find an on-screen seam segment
            sewing_point = sewing_layer.positions[sewing_segment].mean(axis=0)
            sewing_location = screen_point(region,
                float(sewing_point[0]), float(sewing_point[1]), clip=False)
            sewing_picked = manager.refresh_pick(bpy.context, sewing_location)
            if (sewing_picked is not None and manager.hover_pick is not None
                    and manager.hover_pick[1] == "sewing_side"):
                result["sewing_pick_kind"] = manager.hover_pick[1]
                break
        else:
            raise AssertionError(
                f"Sewing-mode batched side pick failed: hover={manager.hover_pick}")

        # The ends of the half under the pointer are drawn by the next pass,
        # so the read that finds an end is the pass after the one that
        # answered with the half.
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        end_plan = manager.last_render_plan
        end_layer = next((layer for layer in end_plan.pick.layers
                          if layer.name == "id_sewing_point"), None)
        if end_layer is None or not len(end_layer.positions):
            raise AssertionError("the half under the pointer drew no ends")
        end_point = end_layer.positions[0]
        end_location = screen_point(region, float(end_point[0]),
                                                    float(end_point[1]),
                                                    clip=False)
        manager.refresh_pick(bpy.context, end_location)
        if (manager.hover_pick is None
                or manager.hover_pick[1] not in ("sewing_start", "sewing_end")):
            raise AssertionError(f"sewing end pick failed: hover={manager.hover_pick}")
        result["sewing_end_kind"] = manager.hover_pick[1]

        # ADD_SEWING1 picks an edge of the outline, not a seam. The active
        # tool owns the sub-mode and puts it back on the next redraw, so a
        # script can only probe it when the tool leaves it alone.
        scene.qmyi.edit_sub_mode = "ADD_SEWING1"
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        if scene.qmyi.edit_sub_mode != "ADD_SEWING1":
            result["add_sewing1"] = "not probed: the active tool reset the sub-mode"
        else:
            add_plan = manager.last_render_plan
            add_layer = next(layer for layer in add_plan.pick.layers
                             if layer.name == "id_edge")
            add_x, add_y = add_layer.positions[0]
            add_location = screen_point(region, float(add_x), float(add_y),
                                                        clip=False)
            manager.refresh_pick(bpy.context, add_location)
            if manager.hover_pick is None or manager.hover_pick[1] != "edge":
                raise AssertionError(
                    f"ADD_SEWING1 edge pick failed: hover={manager.hover_pick}")
            result["add_sewing1_kind"] = manager.hover_pick[1]
        scene.qmyi.edit_sub_mode = "EDGE_VERTEX"
    (output / "results.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")
    print("@@ batched-pick", json.dumps(result), flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zoom-steps", type=int, default=0,
                        help="Apply extra pattern magnification before testing all pick modes")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    try:
        main(Path(args.scene).resolve(), Path(args.out).resolve(), args.zoom_steps)
    finally:
        # A failed assertion must not leave the window open.
        bpy.ops.wm.quit_blender()
