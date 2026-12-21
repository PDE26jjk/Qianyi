"""Run with Blender -b --factory-startup --python-exit-code 1 --python tools/probe_contact_protection.py."""
import importlib.util
import json
from pathlib import Path
import sys

import bpy
import numpy as np


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Start from a blank background process")
    path = Path(__file__).resolve().parents[1] / "Qianyi" / "__init__.py"
    spec = importlib.util.spec_from_file_location("qmyi", path)
    addon = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = addon
    spec.loader.exec_module(addon)
    addon.register()
    from qmyi import qyapi as api
    from qmyi.simulation.scene_capture import collect
    import Qianyi_DP

    print("ENGINE", Qianyi_DP.__file__)
    sim = api.sim
    assert not sim.parameters()["parameters"]["planar_dat"]
    api.projects.create("Contact")
    api.patterns.create([[0, 0], [100, 0], [100, 50], [0, 50]], name="panel")
    api.data.mesh.rebuild()
    assert sim.check_intersections()["clear"]
    assert not sim.status()["prepared"]
    sim.configure(parameters={"gravity": -3.})
    sim.configure(preset="strict", parameters={"pick_omega": 70., "ground": False})
    params = sim.parameters()["parameters"]
    assert params["gravity"] == -3 and params["pick_omega"] == 70
    assert params["planar_dat"] and params["pick_spring"] and params["dat_slide_passes"] == 3
    captured = collect()
    assert captured["json"]["parameters"]["planar_dat"] == 1
    run = sim.prepare()
    sim.step(3)
    before = Qianyi_DP.simulator.get_simulation_data()
    assert sim.check_intersections()["clear"]
    assert bpy.ops.qmyi.contact_inspect() == {'FINISHED'}
    assert bpy.ops.qmyi.contact_memory() == {'FINISHED'}
    assert sim.status()["run_id"] == run["run_id"]
    np.testing.assert_array_equal(before, Qianyi_DP.simulator.get_simulation_data())
    memory = sim.memory_usage()
    assert sum(memory["bytes"].values()) == memory["total_bytes"] > 0
    assert not sim.contact_status()["blocked"]
    json.dumps(memory)
    assert bpy.ops.qmyi.contact_preset(preset="free") == {'FINISHED'}
    assert not sim.parameters()["parameters"]["planar_dat"]
    assert not sim.status()["prepared"]
    # A second coplanar sheet must be reported even with unrelated solver values.
    api.patterns.create([[0, 0], [100, 0], [100, 50], [0, 50]], name="overlap")
    api.data.mesh.rebuild()
    first, second = bpy.data.objects["panel"], bpy.data.objects["overlap"]
    second.matrix_world = first.matrix_world.copy()
    for obj in (first, second):  # Each Blender object owns separate shape keys.
        keys = obj.data.shape_keys.key_blocks
        if "QYSim" in keys:
            buf = np.empty(len(obj.data.vertices)*3, dtype=np.float32)
            keys["QYBasis"].points.foreach_get("co", buf)
            keys["QYSim"].points.foreach_set("co", buf)
    bpy.context.view_layer.update()
    hit = sim.check_intersections()
    assert hit["crossings"] > 0 and set(hit["objects"]) == {"overlap", "panel"}, hit
    try:
        sim.prepare(preset="strict")
    except api.QyapiError as error:
        assert "separated start" in str(error)
    else:
        raise AssertionError("Strict preparation accepted a crossing")
    sim.prepare(preset="free")
    assert not sim.parameters("run")["parameters"]["planar_dat"]
    print("CONTACT PROTECTION PASS")
