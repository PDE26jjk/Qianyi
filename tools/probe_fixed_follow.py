"""Run with Blender -b --factory-startup --python-exit-code 1 --python tools/probe_fixed_follow.py."""

from pathlib import Path
import json
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Qianyi
import Qianyi_DP

Qianyi.register()
from Qianyi import qyapi as api


class CountReads:
    def __init__(self, engine):
        self.engine = engine
        self.reads = 0

    def get_simulation_data(self, *args, **kwargs):
        self.reads += 1
        return self.engine.get_simulation_data(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.engine, name)


def main():
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use an empty background process")
    bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
    api.projects.create("Fixed follow")
    dyn = api.data.simulation
    mesh = api.data.mesh
    for name in ("Wall", "Band"):
        api.patterns.create([[0, 0], [80, 0], [80, 80], [0, 80]], granularity_mm=20, name=name)
    mesh.rebuild()
    for name, height in (("Wall", .001), ("Band", 0.)):
        snap = mesh.read(name, ["material_xy"], space="WORLD")
        xyz = np.column_stack((snap["material_xy"] * .001, np.full(snap["vertex_count"], height)))
        matrix = np.eye(4)
        matrix[2, 2] = 2.
        matrix[:3, 3] = [.01, -.02, .03]
        mesh.write(snap, matrix_world=matrix, vertices=xyz, fixed=np.ones(len(xyz), dtype="f"))
    grounded = {"ground": False, "gravity": 0., "max_vel": 10.}
    setup = api.sim.prepare(preset="free", parameters=grounded)
    token = setup["run_id"]
    parts = {r["object"]: r for r in setup["participants"]}
    def move(name, millimetres):
        v = mesh.read(name, ["vertices"])["vertices"]
        return dict(parts[name], vertices=v+np.array([0., 0., millimetres*.0005]))

    initial = {name: mesh.read(name, ["vertices"])["vertices"] for name in parts}
    targets = [move(name, 1.) for name in parts]
    base = api.sim._bound_engine
    wrapped = CountReads(base())
    api.sim._bound_engine = lambda: wrapped
    try:
        try:
            dyn.advance(token, substeps=1, measure_fixed="no")
        except api.QyapiError as error:
            assert error.code == "INVALID_REQUEST"
        else:
            raise AssertionError("Expected a boolean measurement flag")
        assert api.sim.status()["substeps"] == 0
        eager = dyn.advance(token, substeps=3, sample_every=2, targets=targets)
        assert wrapped.reads == 2, wrapped.reads
        assert [x["step"] for x in eager["samples"]] == [2, 3]
        assert "fixed_drift" not in eager
        wrapped.reads = 0
        delayed = dyn.advance(token, substeps=1, defer=True, sample_every=1,
                              measure_fixed=True, targets=[move(name, 1.) for name in parts])
        note = delayed["fixed_drift"]
        assert note["fixed_vertices"] == sum(r["vertex_count"] for r in parts.values())
        assert note["max_mm"] < .001, note
        assert wrapped.reads == 1
        delayed["samples"][-1]["vertices"][:] = np.nan
        dyn.sync(token)
        assert wrapped.reads == 1
        for name in parts:
            np.testing.assert_allclose(mesh.read(name, ["vertices"])["vertices"],
                                       initial[name]+[0., 0., .001], atol=1.e-6)
        wrapped.reads = 0
        dyn.advance(token, substeps=1, defer=True, sample_every=1)
        dyn.advance(token, substeps=1, defer=True, targets=[move(name, 1.) for name in parts])
        assert wrapped.reads == 1
        dyn.sync(token)
        assert wrapped.reads == 2
        for name in parts:
            np.testing.assert_allclose(mesh.read(name, ["vertices"])["vertices"],
                                       initial[name]+[0., 0., .0015], atol=1.e-6)
        wrapped.reads = 0
        report = dyn.advance(token, substeps=1, defer=True, measure_fixed=True)
        assert report["fixed_drift"]["max_mm"] < .001
        dyn.sync(token)
        assert wrapped.reads == 1
    finally:
        api.sim._bound_engine = base

    # One driven band would penetrate the stationary wall. The current
    # strict solver accepts a shorter displacement and must report it.
    if hasattr(Qianyi_DP.simulator, "inspect_meshes"):
        setup = api.sim.prepare(preset="strict", parameters=grounded, step_h=.0045)
        token = setup["run_id"]
        parts = {r["object"]: r for r in setup["participants"]}
        result = dyn.advance(token, targets=[move("Band", 5.)], substeps=1, measure_fixed=True)
        report = json.loads(json.dumps(result["fixed_drift"]))
        assert report["max_mm"] > 3.9 and report["worst"]["object"] == "Band", report
        assert report["worst"]["vertex"] in range(parts["Band"]["vertex_count"])
        reference = api.sim.inspect(intersections=False)["max_fixed_drift_mm"]
        assert abs(report["max_mm"] - reference) < .001, (reference, report)
        assert abs(report["worst"]["offset_mm"][2] + report["max_mm"]) < .001
        print("Clipped target", report, flush=True)

    # Discard a sampled deferred state. The next solve has different pins
    # and must never apply that cached sample.
    current = api.sim.prepare(preset="free", parameters=grounded)["run_id"]
    dyn.advance(current, substeps=1, sample_every=1, defer=True)
    dyn.discard(current)
    assert api.sim._session.pending_vertices is None
    for name in parts:
        row = mesh.read(name, ["vertices"])
        mesh.write(row, fixed=np.zeros(row["vertex_count"], dtype="f"))
    current = api.sim.prepare(preset="free", parameters=grounded)["run_id"]
    result = dyn.advance(current, substeps=1, measure_fixed=True)
    assert result["fixed_drift"] == {"fixed_vertices": 0, "max_mm": None, "worst": None}
    try:
        dyn.sync(token)
    except api.QyapiError as error:
        assert error.code == "STALE_RUN"
    else:
        raise AssertionError("An earlier run cannot be synced")
    print("Fixed target and readback checks passed", flush=True)


if __name__ == "__main__":
    main()
