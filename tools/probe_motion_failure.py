"""Run in a blank Blender background process with the extension on the Python path."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Qianyi

Qianyi.register()
from Qianyi import qyapi as api


def setup():
    api.projects.create("Motion failure")
    api.patterns.create([[0, 0], [80, 0], [80, 80], [0, 80]], granularity_mm=20, name="Panel")
    mesh = api.data.mesh
    mesh.rebuild()
    material = mesh.read("Panel", ["material_xy"], space="WORLD")
    xy = material["material_xy"] * .001
    mesh.write(material, matrix_world=np.eye(4), vertices=np.column_stack((xy, np.zeros(len(xy)))),
               fixed=np.ones(len(xy), dtype="f"))
    center = xy.mean(axis=0)
    plate = np.array([[-.12, -.12, 0.], [.12, -.12, 0.], [.12, .12, 0.], [-.12, .12, 0.]])
    plate[:, :2] += center
    data = bpy.data.meshes.new("Plate")
    data.from_pydata(plate, [], [(0, 1, 2), (2, 3, 0)])
    data.update()
    obj = bpy.data.objects.new("Plate", data)
    bpy.context.collection.objects.link(obj)
    obj.location.z = .05
    bpy.context.view_layer.update()
    api.data.simulation.register_collider(obj.name)
    return plate, obj


def attempt(method, plate, obj):
    obj.location.z = .05
    bpy.context.view_layer.update()
    run = api.sim.prepare(preset="strict", parameters={"gravity": 0., "ground": False})
    assert "obstruction" not in api.sim.contact_status()
    parts = run["participants"]
    motion = next(p for p in parts if p["role"] == "collider")
    api.sim.step(2)
    if method == "matrix":
        obj.location.z = -.05
        bpy.context.view_layer.update()
    try:
        if method == "matrix":
            api.sim.step(2)
        else:
            goal = dict(motion, vertices=plate - [0., 0., .1])
            api.data.simulation.advance(run["run_id"], substeps=3, targets=[goal])
    except api.QyapiError as error:
        assert error.code == "SOLVER_FAILED" and "blocked" in str(error), error.as_dict()
        report = api.sim.contact_status()
        assert report["blocked"] and not api.sim.status()["prepared"]
        if "obstruction" not in report:
            assert error.entity is None and not error.affected
            print("Legacy contact report", method)
            return False
        cause = error.entity
        assert cause == report["obstruction"], (cause, report)
        assert cause["run_id"] == run["run_id"] and cause["stage"] == "motion"
        assert cause["update"] == (3 if method == "matrix" else 4)
        assert cause["reason"] == "collider_limit" and cause["pair"] in ("VF", "EE")
        assert set(error.affected) == {"Panel", "Plate"}
        indices = []
        for part in cause["features"]:
            row = parts[part["index"]]
            for key in ("object", "owner", "mesh_signature", "role"):
                assert part[key] == row[key]
            assert all(0 <= i < row["vertex_count"] for i in part["vertices"])
            indices.extend(i + row["vertex_offset"] for i in part["vertices"])
            if part["role"] == "collider":
                assert part["driver"] + row["vertex_offset"] == cause["driver"]
        assert tuple(indices) == tuple(cause["vertices"])
        json.dumps(error.as_dict(), allow_nan=False)
        # Caller mutation and subsequent RNA changes must leave the captured names intact.
        cause["features"].clear()
        report["obstruction"]["features"].clear()
        obj.name = "Renamed"
        kept = api.sim.contact_status()["obstruction"]
        assert {p["object"] for p in kept["features"]} == {"Panel", "Plate"}
        obj.name = "Plate"
        print("Located blocked motion", method, kept)
        return True
    raise AssertionError("The plate passed through the fixed cloth")


def main():
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Start with an empty background process")
    bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
    plate, obj = setup()
    reports = [attempt(method, plate, obj) for method in ("array", "matrix")]
    assert reports[0] == reports[1]
    obj.location.z = .05
    bpy.context.view_layer.update()
    api.sim.prepare(preset="free")
    api.sim.step()
    assert "obstruction" not in api.sim.contact_status()
    print("Motion failure probe passed", "located" if reports[0] else "legacy")


if __name__ == "__main__":
    main()
