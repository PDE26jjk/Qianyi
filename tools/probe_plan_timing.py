"""Time snapshot extraction, plan construction and batch creation per mode.

Usage:
    blender.exe -b --factory-startup --python tools/probe_plan_timing.py -- \
        --scene path/to/scene.blend

A click is not a steady frame: it changes the selection, and everything the
plan is built from has to follow. The three numbers per mode are therefore a
cold build, the frame after a selection change, and a frame that changes
nothing.
"""

from __future__ import annotations

import argparse
import importlib.util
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
    return module


def elapsed(started):
    return (time.perf_counter() - started) * 1000.0


def main(scene_path: Path):
    import gpu

    gpu.init()
    import_addon()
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
    source = manager.snapshot_source
    builder = manager.plan_builder
    adapter = manager.render_adapter

    for mode in ("PATTERN", "EDGE", "SEWING"):
        qmyi.edit_mode = mode
        source.clear()
        builder.clear()
        adapter.clear()
        started = time.perf_counter()
        snapshot = source.snapshot(project, qmyi)
        snapshot_cold = elapsed(started)
        started = time.perf_counter()
        plan = builder.build(snapshot)
        plan_cold = elapsed(started)
        started = time.perf_counter()
        for layer in plan.layers:
            adapter._batch_for(layer, False)
        for layer in plan.pick.layers:
            adapter._batch_for(layer, True)
        batch_cold = elapsed(started)

        started = time.perf_counter()
        snapshot = source.snapshot(project, qmyi)
        builder.build(snapshot)
        for layer in plan.layers:
            adapter._batch_for(layer, False)
        for layer in plan.pick.layers:
            adapter._batch_for(layer, True)
        steady = elapsed(started)

        # A click: one edge selected, which is what the editor's own select does.
        edge = project.patterns[0].edges[0]
        entry = project.selected_edges.add()
        entry.uuid = int(edge.global_uuid)
        edge.is_selected = True
        started = time.perf_counter()
        snapshot = source.snapshot(project, qmyi)
        snapshot_click = elapsed(started)
        started = time.perf_counter()
        plan = builder.build(snapshot)
        plan_click = elapsed(started)
        started = time.perf_counter()
        for layer in plan.layers:
            adapter._batch_for(layer, False)
        for layer in plan.pick.layers:
            adapter._batch_for(layer, True)
        batch_click = elapsed(started)

        project.selected_edges.remove(len(project.selected_edges) - 1)
        edge.is_selected = False

        print(f"@@ {mode} cold snapshot={snapshot_cold:.2f} plan={plan_cold:.2f} "
              f"batches={batch_cold:.2f} | click snapshot={snapshot_click:.2f} "
              f"plan={plan_click:.2f} batches={batch_click:.2f} | "
              f"steady={steady:.2f} | layers={len(plan.layers)} "
              f"pick_layers={len(plan.pick.layers)}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    values = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(values.scene).resolve())
