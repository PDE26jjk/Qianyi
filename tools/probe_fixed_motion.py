"""Run in a clean Blender background process with the matching engine available.

    blender -b --factory-startup --python-exit-code 1 --python tools/probe_fixed_motion.py
"""

import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Qianyi

Qianyi.register()
from Qianyi import qyapi as api

check = api.data.diagnostics.inspect_fixed_motion


def must_refuse(run, samples, code):
    try:
        check(run, samples)
    except api.QyapiError as exc:
        assert exc.code == code, exc.as_dict()
    else:
        raise AssertionError(f"Expected {code}")


def main():
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Start with an empty background process")
    bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
    assert "data.diagnostics.inspect_fixed_motion" in api.capabilities()["calls"]
    api.projects.create("Preflight")
    api.patterns.create([[0, 0], [120, 0], [120, 96], [0, 96]], name="Band", granularity_mm=12)
    api.data.mesh.rebuild()
    snap = api.data.mesh.read("Band", ["vertices", "triangles"], space="WORLD")
    tri = snap["triangles"][-1]
    fixed = np.zeros(snap["vertex_count"], dtype="f")
    fixed[tri] = 1
    api.data.constraints.set_weights(snap, fixed=fixed)
    empty = api.sim.prepare()["run_id"]
    report = check(empty, [(1, [])])
    assert report["fixed_faces"] == 1 and report["conflict_frames"] is None

    # A small vertical face through the interior of just the last cloth face.
    a, b, c = snap["vertices"][tri]
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal)
    center = (a + b + c) / 3.
    hit = np.array([center - .02 * normal, center + .02 * normal + .08 * (a - b),
                    center + .02 * normal - .08 * (a - b)])
    offset = np.array([.12, -.08, .13])
    local = hit - offset
    away = local + .1 * normal
    mesh = bpy.data.meshes.new("Probe")
    mesh.from_pydata(away, [], [(0, 1, 2)])
    mesh.update()
    obj = bpy.data.objects.new("Probe", mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = offset
    bpy.context.view_layer.update()
    api.data.simulation.register_collider(obj.name)
    cfg = api.sim.prepare()
    run = cfg["run_id"]
    probe = next(row for row in cfg["participants"] if row["object"] == "Probe")
    target = dict(probe, vertices=local)
    samples = [(11, []), (12, [target]), (13, []), (17, [dict(probe, vertices=away)])]
    before = api.data.simulation.read(run)["vertices"]
    current = bpy.context.scene.frame_current
    report = json.loads(json.dumps(check(run, iter(samples))))
    assert report["samples"] == 4 and report["conflict_frames"] == 2, report
    assert report["first_frame"] == 12 and not report["stopped_on_hit"]
    assert report["affected_faces"] == {"Band": [len(snap["triangles"]) - 1]}
    assert [r["frame"] for r in report["conflicts"]] == [12, 13]
    assert report["conflicts"][0]["contacts"] == [
        dict(cloth="Band", collider="Probe", pairs=1, cloth_face=len(snap["triangles"])-1, collider_face=0)
    ]

    def stop_after_hit():
        yield from samples[:2]
        raise AssertionError("The next frame should not have been read")

    first = check(run, stop_after_hit(), first_only=True)
    assert first["samples"] == 2 and first["stopped_on_hit"]
    # Drive the cloth instead of the obstacle. Convert the same world
    # displacement to its panel-local coordinates.
    band = next(row for row in cfg["participants"] if row["object"] == "Band")
    local_band = api.data.mesh.read("Band", ["vertices", "matrix_world"])
    shift = np.linalg.solve(local_band["matrix_world"][:3, :3], normal * .1)
    moved = dict(band, vertices=local_band["vertices"] + shift)
    assert check(run, [(3, [moved])])["first_frame"] == 3
    must_refuse(run, [], "INVALID_REQUEST")
    must_refuse(run, [(1, []), (1, [])], "INVALID_REQUEST")
    must_refuse(run, [(1, [target, target])], "INVALID_INDICES")
    must_refuse(run, [(1, [dict(target, mesh_signature="stale")])], "MESH_SIGNATURE_MISMATCH")
    must_refuse(run, [(1, [dict(target, vertices=local*np.nan)])], "INVALID_ARRAY")
    assert check(run, [(1, [])])["conflict_frames"] == 0
    assert api.sim.status()["substeps"] == 0 and bpy.context.scene.frame_current == current
    np.testing.assert_array_equal(before, api.data.simulation.read(run)["vertices"])

    def retire_on_exhaustion():
        yield 1, []
        api.data.simulation.discard(run)

    must_refuse(run, retire_on_exhaustion(), "STALE_RUN")

    # Partial constraints cannot certify an entire face.
    fixed[tri[0]] = 0
    api.data.constraints.set_weights(snap, fixed=fixed)
    partial = api.sim.prepare()
    must_refuse(run, samples, "STALE_RUN")
    report = check(partial["run_id"], [(1, [])])
    assert report["fixed_faces"] == 0 and report["conflict_frames"] is None
    assert report["affected_faces"] == {}

    fixed[tri[0]] = 1
    attached = np.zeros_like(fixed)
    attached[tri[0]] = 1
    api.data.constraints.set_weights(snap, fixed=fixed, attached=attached)
    attached_run = api.sim.prepare()["run_id"]
    assert check(attached_run, [(1, [])])["fixed_faces"] == 0

    api.data.constraints.set_weights(snap, attached=np.zeros_like(fixed))
    api.patterns.set_simulation_state("Band", "FROZEN")
    frozen = api.sim.prepare()["run_id"]
    assert check(frozen, [(1, [])])["fixed_faces"] == len(snap["triangles"])
    print("Fixed motion preflight passed", flush=True)


if __name__ == "__main__":
    main()
