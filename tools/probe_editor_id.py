"""Capture and verify the pattern-editor ID pass in an explicit UI scene.

Usage from a visible Blender process is:

    blender.exe --factory-startup --python tools/probe_editor_id.py -- \
        --scene path/to/Polar_Patterns.blend --out path/to/id_probe

The scene argument is mandatory. This probe is intentionally separate from the
CPU-only fixture probes because GPU ID buffers and a Node Editor window are
required. It writes one raw ID image per edit mode, a visible Edge-mode
screenshot, and ``results.json`` with the decoded ID counts.
"""

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import gpu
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


def read_id_image(manager):
    with manager.id_texture.bind():
        framebuffer = gpu.state.active_framebuffer_get()
        raw = framebuffer.read_color(
            0, 0, manager.id_texture.width, manager.id_texture.height,
            4, 0, "FLOAT")
    pixels = np.asarray(raw, dtype=np.float32).reshape(
        manager.id_texture.height, manager.id_texture.width, 4)
    return np.clip(np.round(pixels * 255.0), 0, 255).astype(np.uint8)


def save_image(name, raw, output):
    image = bpy.data.images.get(name) or bpy.data.images.new(
        name, width=raw.shape[1], height=raw.shape[0], alpha=True)
    image.pixels = (raw.astype(np.float32) / 255.0).ravel()
    image.filepath_raw = str(output / f"{name}.png")
    image.file_format = "PNG"
    image.save()


def decoded_ids(raw):
    rgba = (raw.astype(np.uint32))
    values = ((rgba[:, :, 0] << 24) | (rgba[:, :, 1] << 16)
              | (rgba[:, :, 2] << 8) | rgba[:, :, 3]).astype(np.int32)
    return {int(value) for value in np.unique(values)
            if int(value) not in (-1, 0, 255)}


def main(scene_path, output):
    output.mkdir(parents=True, exist_ok=True)
    import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)

    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == "NODE_EDITOR")
    region = next(r for r in area.regions if r.type == "WINDOW")
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    global_data = sys.modules["qmyi"].global_data
    scene = bpy.context.scene
    results = {"scene": str(scene_path), "modes": {}}

    with bpy.context.temp_override(window=window, area=area, region=region):
        for mode in ("PATTERN", "EDGE", "SEWING"):
            scene.qmyi.edit_mode = mode
            manager.id_pass_dirty = True
            manager.draw_id(bpy.context, force=True)
            raw = read_id_image(manager)
            save_image(f"id_{mode.lower()}", raw, output)
            visible_ids = decoded_ids(raw)
            resolved = sum(
                manager.resolve(index) is not None
                for index in manager.pick_of_id
            )
            fallback_resolved = sum(
                global_data.get_obj_by_uuid(index, check_uuid=False) is not None
                for index in visible_ids
            )
            results["modes"][mode] = {
                "id_width": int(raw.shape[1]),
                "id_height": int(raw.shape[0]),
                "pick_entries": len(manager.pick_of_id),
                "resolved_entries": int(resolved),
                "visible_ids": len(visible_ids),
                "fallback_resolved": int(fallback_resolved),
                "view_state": manager.last_id_view_state,
            }

        before = manager._id_view_state(bpy.context)
        bpy.ops.view2d.zoom(deltax=90, deltay=90, use_cursor_init=False)
        after = manager._id_view_state(bpy.context)
        results["view_state_changed"] = before != after and before is not None and after is not None

        scene.qmyi.edit_mode = "EDGE"
        manager.id_pass_dirty = True
        manager.draw_id(bpy.context, force=True)
        bpy.ops.screen.screenshot(filepath=str(output / "visible_edge.png"))

    results["view_state_before"] = before
    results["view_state_after"] = after
    edge = results["modes"]["EDGE"]
    sewing = results["modes"]["SEWING"]
    pattern = results["modes"]["PATTERN"]
    if edge["pick_entries"] == 0 or edge["resolved_entries"] != edge["pick_entries"]:
        raise AssertionError(f"edge ID entries are incomplete: {edge}")
    if sewing["pick_entries"] == 0 or sewing["resolved_entries"] != sewing["pick_entries"]:
        raise AssertionError(f"sewing ID entries are incomplete: {sewing}")
    project = next(tree for tree in bpy.data.node_groups
                   if tree.bl_idname == "QianyiNodeTree")
    pattern_fallback = sum(
        (global_data.get_obj_by_uuid(int(item.global_uuid), check_uuid=False) is not None
         and global_data.get_obj_by_uuid(int(item.global_uuid), check_uuid=False).global_uuid
         == item.global_uuid)
        for item in project.patterns)
    results["pattern_fallback"] = {
        "patterns": len(project.patterns),
        "resolved": int(pattern_fallback),
    }
    if pattern_fallback != len(project.patterns):
        raise AssertionError(f"pattern UUID fallback is incomplete: {results['pattern_fallback']}")
    if not results["view_state_changed"]:
        raise AssertionError("view2d state did not change after zoom")
    (output / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("@@ editor-id", json.dumps(results, ensure_ascii=False), flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(args.scene).resolve(), Path(args.out).resolve())
