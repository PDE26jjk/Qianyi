"""Verify document and GPU plan caches reset across clear and file load.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_batched_lifecycle.py -- \
        --scene path/to/scene.blend --out path/to/output

The editor keeps the plan it drew last, so a reset that left one behind would
draw a replaced document from the plan of the one before it. The frames come
from the window's own redraw.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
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


def reload_addon():
    sys.modules["qmyi"].unregister()
    names = sorted((name for name in sys.modules
                    if name == "qmyi" or name.startswith("qmyi.")),
                   key=len, reverse=True)
    for name in names:
        del sys.modules[name]
    import_addon()


def editor_context():
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == "NODE_EDITOR")
    region = next(region for region in area.regions if region.type == "WINDOW")
    return window, area, region


def main(scene_path: Path, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    scene = bpy.context.scene
    scene.qmyi.edit_mode = "EDGE"
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    # The probe is about the batched path, whatever the session's default is.
    manager.set_batched_renderer(True)
    window, area, region = editor_context()
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        first = manager.last_render_plan
        if first is None:
            raise AssertionError("initial batched plan was not built")
        manager.reset_document()
        if manager.last_render_plan is not None:
            raise AssertionError("reset retained the old render plan")
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        second = manager.last_render_plan
        if second is None or second is first:
            raise AssertionError("clear did not force a fresh render plan")

    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    manager.set_batched_renderer(True)
    window, area, region = editor_context()
    if manager.last_render_plan is not None:
        raise AssertionError("file load retained a document render plan")
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.context.scene.qmyi.edit_mode = "EDGE"
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        if manager.last_render_plan is None:
            raise AssertionError("file load did not rebuild the render plan")
    reload_addon()
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    manager.set_batched_renderer(True)
    if manager.last_render_plan is not None:
        raise AssertionError("deep addon reload retained the render plan")
    window, area, region = editor_context()
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.context.scene.qmyi.edit_mode = "EDGE"
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
        if manager.last_render_plan is None:
            raise AssertionError("deep addon reload did not rebuild the render plan")
    result = {"clear_rebuilt": True, "file_load_rebuilt": True,
              "addon_reload_rebuilt": True}
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("@@ batched-lifecycle", json.dumps(result), flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(args.scene).resolve(), Path(args.out).resolve())
