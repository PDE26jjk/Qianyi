"""Compare legacy and batched editor redraws in the same Blender session.

Usage:
    blender.exe --factory-startup -p 20 20 1860 1080 \
        --python tools/probe_compare_draw_paths.py -- \
        --scene path/to/scene.blend --out path/to/output

One session, both paths: the redraw times, a screenshot of each, and whether
the two logical pick tables hold the same entries.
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


def main(scene_path: Path, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    import_addon()
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=True)
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == "NODE_EDITOR")
    region = next(region for region in area.regions if region.type == "WINDOW")
    scene = bpy.context.scene
    scene.qmyi.edit_mode = "EDGE"
    manager = sys.modules["qmyi"].global_data.temp_draw_manager
    values = {}
    logical_comparison = {}
    with bpy.context.temp_override(window=window, area=area, region=region):
        for name, enabled in (("legacy", False), ("batched", True)):
            manager.set_batched_renderer(enabled)
            timings = []
            for _ in range(3):  # one warm-up and two steady redraws
                started = time.perf_counter()
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
                timings.append((time.perf_counter() - started) * 1000.0)
            bpy.ops.screen.screenshot(filepath=str(output / f"{name}.png"))
            values[name] = timings
        for mode in ("EDGE", "SEWING"):
            scene.qmyi.edit_mode = mode
            entries = {}
            for name, enabled in (("legacy", False), ("batched", True)):
                manager.set_batched_renderer(enabled)
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=2)
                entries[name] = sorted(
                    (int(pattern.global_uuid), str(kind), int(element_uuid))
                    for pattern, kind, element_uuid in manager.pick_of_id.values())
            logical_comparison[mode] = {
                "same_logical_entries": entries["legacy"] == entries["batched"],
                "legacy_count": len(entries["legacy"]),
                "batched_count": len(entries["batched"]),
            }
    values["logical_entries"] = logical_comparison
    (output / "results.json").write_text(
        json.dumps(values, indent=2), encoding="utf-8")
    print("@@ compare-draw", json.dumps(values), flush=True)
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    main(Path(args.scene).resolve(), Path(args.out).resolve())
