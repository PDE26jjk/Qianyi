"""Run with Blender -b --factory-startup --python-exit-code 1 --python tools/probe_solver_settings.py."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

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
        json.dumps(exc.as_dict())
        return
    raise AssertionError(f"Expected {code} from {fn.__name__}")


def reopen(path):
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    return bpy.context.scene.qmyi.solver


def compatibility(folder):
    schema = sim.parameter_schema()
    defaults = sim.presets()["fitting_v1"]["parameters"]
    json.dumps(schema)
    assert "debug_e_id" not in schema
    assert defaults["pd_iters"] == 2 and defaults["linear_iters"] == 6
    assert defaults["pd_first_linear_iters"] == 20
    panel = reopen(folder / "unset.blend")
    assert sim.parameters()["stored"] == []
    expected = dict(smooth_times=3, pd_iters=5, linear_iters=5, pd_hessian_every=2,
                    max_vel=1., pd_drag_follow=.1, creep_damping=50., vf_force_k=.42,
                    ee_force_k=.23, ef_force_k=1., vf_force_type=0, ee_force_type=0,
                    sewing_k=40010., sewing_snap_dist=.03)
    for k, v in (defaults | expected).items():
        assert schema[k]["default"] == v and panel.as_dict()[k] == np.float32(v), k
    panel.pd_iters, panel.linear_iters = 5, 2
    panel = reopen(folder / "explicit.blend")
    assert (panel.pd_iters, panel.linear_iters) == (5, 2)
    panel.pd_iters, panel.linear_iters = 7, 13
    panel.add_custom("warm_start", 2)
    panel = reopen(folder / "legacy.blend")
    row = sim.parameters()
    assert row["sources"]["warm_start"] == "custom"
    assert row["parameters"]["pd_first_linear_iters"] == 20
    assert (panel.pd_iters, panel.linear_iters) == (7, 13)
    panel.warm_start = 1
    refused("INVALID_REQUEST", sim.parameters)
    sim.configure(parameters={"warm_start": 2})
    assert not panel.custom and panel.warm_start == 2
    panel.load_defaults()


def runs(folder):
    api.projects.create("Settings")
    api.patterns.create([[0, 0], [100, 0], [100, 50], [0, 50]], name="panel")
    api.data.mesh.rebuild()
    api.poses.save("start")
    refused("STALE_RUN", sim.parameters, "run")
    first = sim.prepare()
    sim.step(3)
    expected = api.data.mesh.read("panel", "vertices", "WORLD")["vertices"]
    api.poses.restore("start")
    temporary = sim.prepare("PDNewton", {"gravity": 0, "pcg_levels": 0}, .002)
    assert temporary["parameters"]["gravity"] == 0
    assert temporary["parameters"]["linear_iters"] == 5
    temporary["parameters"]["gravity"] = 1
    assert sim.parameters("run")["parameters"]["gravity"] == 0
    refused("STALE_RUN", sim.configure, run_id=first["run_id"])
    for bad in ({"pd_iters": 1.5}, {"gravity": float("nan")}, {"warm_start": 4},
                {"solver_name": "PDNewton"}, {"ground": 2}, {"typo": 3}):
        # Each refusal must preserve the previously prepared run.
        refused("INVALID_REQUEST", sim.prepare, parameters=bad)
    refused("INVALID_REQUEST", sim.prepare, step_h=.002, parameters={"step_h": .004})
    assert sim.status()["run_id"] == temporary["run_id"]
    sim.step(3)
    api.poses.restore("start")
    repeated = sim.prepare(parameters={})
    assert first["configuration_id"] == repeated["configuration_id"]
    sim.step(3)
    np.testing.assert_allclose(api.data.mesh.read("panel", "vertices", "WORLD")["vertices"],
                               expected, atol=1e-5)
    sim.configure(parameters={"pcg_levels": 0})
    refused("STALE_RUN", sim.parameters, "run")
    chosen = sim.prepare(preset="fitting_v1", parameters={"linear_iters": 9})
    assert chosen["parameters"]["pd_iters"] == 2 and chosen["parameters"]["linear_iters"] == 9
    token = chosen["run_id"]
    api.data.simulation.advance(token, substeps=2, defer=True)
    refused("UNSYNCED_RESULTS", sim.configure, run_id=token)
    api.data.simulation.sync(token)
    saved = sim.configure(run_id=token)
    assert chosen["configuration_id"] == saved["configuration_id"]
    reopen(folder / "delivery.blend")
    refused("STALE_RUN", sim.configure, run_id=token)
    assert sim.prepare()["configuration_id"] == saved["configuration_id"]


def starts():
    from qmyi.model.solver_settings import Settings
    from qmyi.simulation.simulation_manager import animation_frame_timing, simulation_manager
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = 24, 1.
    controls = scene.qmyi.simulation
    controls.animation_use_solver_step = True
    sim.configure(step_h=.0024)
    assert animation_frame_timing(scene)[0] == 18
    trial = sim.prepare(step_h=.001)
    try:
        assert sim.start()["configuration_id"] == trial["configuration_id"]
        assert simulation_manager._step_h() == np.float32(.001)
        refused("RUN_ACTIVE", sim.configure, step_h=.003)
    finally:
        sim.stop()
    sim.prepare(step_h=.001)
    try:
        controls.enable_free_simulation = True
        assert sim.parameters("run")["configuration_id"] == sim.parameters()["configuration_id"]
        assert simulation_manager._step_h() == np.float32(.0024)
    finally:
        controls.enable_free_simulation = False
    try:
        controls.simulation_with_animation = True
        assert sim.parameters("run")["configuration_id"] == sim.parameters()["configuration_id"]
        scene.frame_set(2)
    finally:
        controls.simulation_with_animation = False
    sim.prepare()
    with patch.object(Settings, "submit", side_effect=RuntimeError("submission failure")):
        refused("SOLVER_FAILED", sim.prepare)
    assert not sim.status()["engine_bound"]
    refused("STALE_RUN", sim.parameters, "run")


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Start from a blank background process")
    register()
    from qmyi import qyapi as api
    sim = api.sim
    with tempfile.TemporaryDirectory() as path:
        compatibility(Path(path))
        runs(Path(path))
        starts()
    print("Solver settings checks passed", flush=True)
