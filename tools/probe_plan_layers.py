"""Dump the neutral plan's layers per mode, without a GPU context.

Usage:
    blender.exe -b --factory-startup --python tools/probe_plan_layers.py -- \
        --scene path/to/scene.blend

The plan is plain data, so this runs in background Blender: it says what the
builder asked for, which is where a wrong colour or a layer that should not be
there in this mode shows up before any pixel does.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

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
    return module


def describe(layer):
    colors = None
    if layer.colors is not None and len(layer.colors):
        unique = np.unique(np.asarray(layer.colors), axis=0)
        colors = [[round(float(value), 3) for value in row] for row in unique[:6]]
        if len(unique) > 6:
            colors.append(f"... {len(unique)} distinct")
    return {
        "name": layer.name,
        "kind": layer.kind.value,
        "primitive": layer.primitive.value,
        "order": layer.order,
        "points": int(layer.positions.shape[0]),
        "segments": int(layer.indices.shape[0]) if layer.indices is not None else 0,
        "width": float(layer.line_width),
        "size": float(layer.point_size),
        "blend": layer.blend.value,
        "colors": colors,
        "pick_ids": int(layer.pick_ids.shape[0]) if layer.pick_ids is not None else 0,
    }


def main(scene_path: Path):
    import gpu

    gpu.init()  # background Blender has a real GPU context once this is called
    addon = import_addon()
    from qmyi import global_data

    global_data.renderers_enabled = True
    from qmyi.registration import core_modules

    for name in core_modules:
        importlib.import_module(f"qmyi.{name}")
    for name in core_modules:
        module = sys.modules.get(f"qmyi.{name}")
        if module is not None and hasattr(module, "register"):
            module.register()

    bpy.ops.wm.open_mainfile(filepath=str(scene_path))
    scene = bpy.context.scene
    qmyi = scene.qmyi
    project = next(tree for tree in bpy.data.node_groups
                   if tree.bl_idname == "QianyiNodeTree")
    manager = global_data.temp_draw_manager
    for mode in ("PATTERN", "EDGE", "SEWING"):
        qmyi.edit_mode = mode
        manager.snapshot_source.clear()
        manager.plan_builder.clear()
        snapshot = manager.snapshot_source.snapshot(project, qmyi)
        plan = manager.plan_builder.build(snapshot)
        print(f"@@ mode {mode} patterns={len(snapshot.patterns)} "
              f"sewings={len(snapshot.sewings)}", flush=True)
        for layer in plan.layers:
            print("@@ visible", describe(layer), flush=True)
        for layer in plan.pick.layers:
            print("@@ pick   ", describe(layer), flush=True)
        print(f"@@ pick entries={len(plan.pick.entries)}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
