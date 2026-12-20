"""Run with blender -b --factory-startup --python-exit-code 1 --python tools/probe_wind.py."""

import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
import time

import bpy
import numpy as np


def register():
    path = Path(__file__).resolve().parents[1] / "Qianyi" / "__init__.py"
    spec = importlib.util.spec_from_file_location("qmyi", path)
    addon = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = addon
    spec.loader.exec_module(addon)
    addon.register()


def refused(code, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except api.QyapiError as exc:
        assert exc.code == code, exc.as_dict()
        return
    raise AssertionError(f"Expected {code} from {fn.__name__}")


def swatch():
    api.projects.create("Wind")
    api.patterns.create([[0, 0], [120, 0], [120, 120], [0, 120]], name="flag", granularity_mm=10)
    api.data.mesh.rebuild()
    row = api.data.mesh.read("flag", fields=["material_xy"], space="WORLD")
    xy = row["material_xy"]
    pos = np.column_stack((xy * .001, np.full(len(xy), .5)))
    api.data.mesh.write(row, vertices=pos, fixed=(xy[:, 1] >= 119.99).astype(np.float32))
    api.poses.save("flat")


def manual():
    panel = bpy.context.scene.qmyi.solver
    assert sim.wind()["resolved"]["mode"] == "OFF"
    panel.add_custom("wind_x", 3.)
    assert sim.wind()["resolved"]["velocity"] == [3., 0., 0.]
    sim.configure(wind={"mode": "OFF", "wind_turbulence": .2})
    assert sim.wind()["resolved"]["parameters"]["wind_turbulence"] == 0.
    assert sim.wind()["authored"]["velocity"][0] == 3.
    panel.load_defaults()
    for edit in ({"velocity": [1, 0]}, {"wind_gust_frequency": 0}, {"air_density": -1},
                 {"wind_z": float("nan")}, {"gravity": 0}, {"wind_gust": -1}):
        # Each invalid field must leave the scene unchanged.
        refused("INVALID_REQUEST", sim.configure, wind=edit)
    refused("INVALID_REQUEST", sim.prepare, solver="Explicit", wind={"mode": "MANUAL"})
    offsets = []
    for velocity, pressure in ((0., 0.), (4., 0.), (-4., 0.), (0., 3.)):
        # Restore a common undeformed pose before changing the load.
        api.poses.restore("flat")
        api.patterns.set_pressure("flag", pressure)
        trial = sim.prepare(parameters=PARAMS, wind={"mode": "MANUAL" if velocity else "OFF",
                                                   "velocity": [0, 0, velocity]})
        sim.step(10)
        xyz = api.data.mesh.read("flag", "vertices", space="WORLD")["vertices"]
        assert np.isfinite(xyz).all()
        offsets.append(float((xyz[:, 2] - .5).mean()) * 1000)
    print("Mean Z offsets in mm", offsets, flush=True)
    assert abs(offsets[0]) < .001 and offsets[1] > 1 and offsets[2] < -1 and offsets[3] > 0
    assert abs(offsets[1] + offsets[2]) < .05
    api.patterns.set_pressure("flag", 0.)
    api.poses.restore("flat")
    token = sim.prepare(parameters=PARAMS, wind={"velocity": [1, 0, 0]})["run_id"]
    dyn.set_wind(token, velocity=[0, 0, -2], wind_turbulence=.1)
    assert sim.wind("run")["last_submitted"]["velocity"] == [1., 0., 0.]
    dyn.advance(token, substeps=3, defer=True)
    assert sim.wind("run")["last_submitted"]["step"] == 1
    dyn.set_wind(token, mode="OFF")
    dyn.advance(token, substeps=2)
    sample = sim.wind("run")["last_submitted"]
    assert sample["step"] == 4 and sample["speed_m_s"] == sample["parameters"]["wind_turbulence"] == 0.
    sim.step(2)
    assert sim.wind("run")["last_submitted"] == sample
    assert sim.status()["run_id"] == token
    sim.prepare()
    refused("STALE_RUN", dyn.set_wind, token, velocity=[1, 2, 3])
    assert sim.wind("run")["last_submitted"]["speed_m_s"] == 0.
    print("Manual wind checks passed", flush=True)


def controller(folder):
    from qmyi.simulation import scene_capture
    from qmyi.simulation.simulation_manager import simulation_manager as manager

    scene = bpy.context.scene
    bpy.ops.object.effector_add(type="WIND")
    obj = bpy.context.object
    parent = bpy.data.objects.new("Parent", None)
    scene.collection.objects.link(parent)
    obj.parent = parent
    obj.scale = (4, 5, 6)
    for frame, angle, strength in ((1, 0., 3.), (2, math.pi/2, 3.), (3, math.pi/2, -3.)):
        # Each keyframe describes one independently sampled controller pose.
        parent.rotation_euler[1] = angle
        parent.keyframe_insert(data_path="rotation_euler", frame=frame)
        obj.field.strength = strength
        obj.field.keyframe_insert(data_path="strength", frame=frame)
    scene.frame_set(1)
    refused("INVALID_REQUEST", sim.configure, wind={"object": obj.name, "velocity": [1, 0, 0]})
    run = sim.prepare(parameters=PARAMS, wind={"object": obj.name, "scale": 2})
    sim.configure(run_id=run["run_id"])
    obj.name = "Fan"
    path = str(folder / "air.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    refused("STALE_RUN", dyn.set_wind, run["run_id"], mode="OFF")
    scene = bpy.context.scene
    assert sim.wind()["authored"]["object"] == "Fan"
    controls = scene.qmyi.simulation
    controls.animation_use_solver_step = True
    controls.simulation_with_animation = True
    try:
        for frame, expected in ((1, [0, 0, 6]), (2, [6, 0, 0]), (3, [-6, 0, 0])):
            # Hold one evaluated vector over the entire timeline interval.
            scene.frame_set(frame)
            sample = sim.wind("run")["last_submitted"]
            assert sample["frame"] == frame
            np.testing.assert_allclose(sample["velocity"], expected, atol=1e-5)
    finally:
        controls.simulation_with_animation = False
    captured = scene_capture.collect()["json"]
    assert captured["wind"]["object"] == "Fan" and captured["wind"]["frame"] == 3
    assert abs(captured["parameters"]["wind_x"] + 6) < 1e-5
    scene.frame_set(1)
    controls.enable_free_simulation = True
    try:
        scene.frame_set(3)
        manager._apply_blender_data()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and manager.last_wind.frame != 3:
            time.sleep(.01)
        assert manager.last_wind.frame == 3
        bpy.data.objects.remove(scene.objects["Fan"], do_unlink=True)
        manager._apply_blender_data()
        assert not manager.running and not controls.enable_free_simulation
        assert "Wind" in sim.status()["last_error"]
        assert manager.pending_wind is manager.last_wind is None
    finally:
        sim.stop()
    refused("WIND_SOURCE", sim.prepare)
    sim.configure(wind={"mode": "OFF"})
    sim.prepare()
    assert sim.wind("run")["last_submitted"]["speed_m_s"] == 0
    print("Blender wind checks passed", flush=True)


def switch_file(folder):
    # Use independent scenes in one process to exercise the engine's persistent map.
    scene = bpy.context.scene
    scene.qmyi.solver.load_defaults()
    path = str(folder / "calm.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    sim.prepare(parameters=PARAMS, wind={"velocity": [0, 0, 4], "wind_turbulence": .5})
    sim.step(3)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    api.poses.restore("flat")
    sim.prepare(parameters=PARAMS)
    sim.step(10)
    xyz = api.data.mesh.read("flag", "vertices", space="WORLD")["vertices"]
    np.testing.assert_allclose(xyz[:, 2], .5, atol=1e-6)
    bpy.ops.object.effector_add(type="WIND")
    obj = bpy.context.object
    run = sim.prepare(parameters=PARAMS, wind={"object": obj.name})
    obj.field.type = "FORCE"
    refused("WIND_SOURCE", sim.step)
    refused("STALE_RUN", dyn.set_wind, run["run_id"], mode="OFF")
    assert sim.wind()["resolved"]["mode"] == "OFF"
    print("Cross-file and invalid binding checks passed", flush=True)


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use a blank background process")
    register()
    from qmyi import qyapi as api
    sim, dyn = api.sim, api.data.simulation
    PARAMS = dict(gravity=0., ground=False, step_h=.001)
    swatch()
    manual()
    with tempfile.TemporaryDirectory() as tmp:
        controller(Path(tmp))
        switch_file(Path(tmp))
    json.dumps(sim.wind(), allow_nan=False)
    print("Wind checks passed", flush=True)
