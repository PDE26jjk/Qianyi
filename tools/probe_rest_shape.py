"""Run with blender -b --factory-startup --python-exit-code 1 --python tools/probe_rest_shape.py."""

import importlib.util
from pathlib import Path
import sys
import tempfile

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


def rectangle(name, width=100):
    api.patterns.create([[0, 0], [width, 0], [width, 80], [0, 80]], name=name, granularity_mm=10)


def check_pairs():
    run = api.sim.prepare()
    for name, x, change in (("left", 100, .03), ("right", 0, -.1)):
        # Locate edges independently from material endpoints, including after remeshing.
        row = mesh.read(name, ["edges", "material_xy", "angles", "compress"])
        xy = row["material_xy"][row["edges"]]
        seam = np.all(np.isclose(xy[:, :, 0], x, atol=.0001), axis=1)
        line = np.all(np.isclose(xy[:, :, 1], 40, atol=.0001), axis=1)
        assert seam.sum() == run["stitches"] - 1
        np.testing.assert_allclose(row["compress"], np.where(seam, change, 0), atol=1e-6)
        if name == "left":
            assert line.any()
            np.testing.assert_allclose(row["angles"], np.where(line, -.55, np.where(seam, .2, 0)), atol=1e-6)
        else:
            assert not np.any(row["angles"])
    return run


def round_trip(folder):
    from qmyi.simulation import scene_capture, scene_package
    api.projects.create("Fold")
    rectangle("left")
    rectangle("right")
    api.patterns.add_internal_line("left", [[0, 40], [50, 40], [100, 40]])
    api.sewings.sew(("left", 1), ("right", 3), flip=True)
    mesh.rebuild()
    before = mesh.status("left")
    edge = api.refs.describe("left")["paths"][1]["edges"][0]
    seam = api.sewings.list()["sewings"][0]["ref"]
    token = api.sim.prepare()["run_id"]
    neutral = scene_capture.collect()
    assert not any(k.endswith(("_compress", "_angles")) for k in neutral["arrays"])
    refused("INVALID_REST_SHAPE", api.patterns.set_edge_rest, "left", 0, fold_angle_rad=.4)
    refused("INVALID_REQUEST", api.patterns.set_edge_rest, "left", edge, shortening=1.)
    refused("INVALID_REQUEST", api.sewings.set_rest, seam, shortening_a=.3, shortening_b=np.nan)
    assert api.sewings.list()["sewings"][0]["sides"][0]["shortening"] == 0
    api.data.simulation.advance(token, substeps=1, defer=True)
    refused("UNSYNCED_RESULTS", api.patterns.set_edge_rest, "left", edge, shortening=.1)
    api.data.simulation.sync(token)
    api.patterns.set_edge_rest("left", edge, fold_angle_rad=.55, whole_line=True)
    refused("STALE_RUN", api.data.simulation.advance, token, substeps=1)
    api.sewings.set_rest(seam, fold_angle_rad=-.2, shortening_b=.1, shortening_a=-.03)
    assert before["mesh_signature"] == mesh.status("left")["mesh_signature"]
    assert not mesh.status("left")["pending"]
    refused("INVALID_REST_SHAPE", api.sim.prepare, parameters={"bending_model": 0})
    run = check_pairs()
    # The material arrays are a property of the final grid, independent of solver choice.
    from qmyi.model.solver_params import SOLVERS
    from qmyi.simulation.simulation_manager import build_scene_payload
    for solver in SOLVERS:  # Compare frontend payloads without starting another engine.
        entries, rows = build_scene_payload(ensure_shape_keys=False, solver=solver,
                                            parameters={"bending_model": 2})
        assert len(rows) == 1 and len(entries) == 2
        for entry in entries:  # Different mesh edge orders and seam sides.
            name = entry["obj"].qmyi_simulation_props.pattern.name
            expected = mesh.read(name, ["angles", "compress"])
            for field in ("angles", "compress"):
                np.testing.assert_array_equal(entry.get(field, np.zeros_like(expected[field])),
                                              expected[field])
    cap = scene_capture.collect(solver=run["solver"], parameters=run["parameters"])
    scene_package.write(cap, folder)
    assert not scene_package.compare(cap, scene_package.read(folder))
    for field in ("angles", "compress"):  # Inspect both optional capture arrays.
        np.testing.assert_array_equal(cap["arrays"]["obj0_" + field], mesh.read("left", field)[field])
    path = str(folder / "fold.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    check_pairs()
    doc = api.garments.export_spec()["document"]
    api.patterns.set_granularity("left", 6.)
    mesh.rebuild()
    assert check_pairs()["stitches"] > run["stitches"]
    api.sewings.reverse(0, side=1)
    mesh.rebuild()
    check_pairs()
    api.patterns.set_edge_rest("left", 1, shortening=.4)
    refused("INVALID_REST_SHAPE", api.sim.prepare)
    api.patterns.set_edge_rest("left", 1, shortening=0.)
    api.patterns.set_simulation_state("right", "EXCLUDED")
    api.sim.prepare()
    assert not np.any(mesh.read("left", "compress")["compress"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.garments.import_spec(doc)
    check_pairs()


def disjoint():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.projects.create("Paths")
    rectangle("A", 120)
    rectangle("B", 120)

    def side(name, edge, spans):
        e = api.patterns.export_spec(name)["sketch"]["outline"]["edges"][edge]["id"]
        return dict(pattern=name, spans=[dict(path="outline", start=[e, a], end=[e, b], reverse=a > b)
                                         for a, b in spans])

    ref = api.sewings.create(side("A", 0, [(0, .25), (.9, .6)]), side("B", 2, [(.95, .7), (.2, .5)]))
    api.sewings.set_rest(ref, fold_angle_rad=.45, shortening_a=.1, shortening_b=-.05)
    mesh.rebuild()
    api.sim.prepare()
    for name, ranges, y, c in (("A", [(0, 30), (72, 108)], 0, -.1), ("B", [(6, 36), (60, 96)], 80, .05)):
        # Each instance has a different direction, span layout and side value.
        row = mesh.read(name, ["edges", "material_xy", "angles", "compress"])
        xy = row["material_xy"][row["edges"]]
        x = xy[:, :, 0]
        inside = np.logical_or.reduce([((x >= a-.001) & (x <= b+.001)).all(1) for a, b in ranges])
        mask = inside & np.all(np.isclose(xy[:, :, 1], y, atol=.001), axis=1)
        assert mask.any()
        np.testing.assert_allclose(row["compress"], np.where(mask, c, 0), atol=1e-6)
        np.testing.assert_allclose(abs(row["angles"]), np.where(mask & (name == "A"), .45, 0), atol=1e-6)


def topology():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.projects.create("Topology")
    pats = api.patterns
    rectangle("panel")
    pats.add_internal_line("panel", [[0, 40], [100, 40]])
    pats.set_edge_rest("panel", 0, path=1, fold_angle_rad=.32)
    other = pats.copy("panel", mirror=True)["name"]
    mesh.rebuild()
    api.sim.prepare()
    for name in ("panel", other):  # Separate material frames on a shared sketch.
        row = mesh.read(name, ["matrix_world", "angles"])
        assert np.sign(np.sum(row["angles"])) == -np.sign(np.linalg.det(row["matrix_world"]))
    pats.detach(other)
    pats.set_edge_rest("panel", 0, path=1, fold_angle_rad=0.)
    mesh.rebuild()
    assert np.any(mesh.read(other, "angles")["angles"])
    assert not np.any(mesh.read("panel", "angles")["angles"])
    rectangle("split")
    pats.set_edge_rest("split", 0, shortening=.1)
    pats.add_point("split", 0, [50, 0])
    edges = api.data.geometry.read("split")["paths"][0]["edges"]
    assert edges[0]["shortening"] == edges[1]["shortening"] == np.float32(.1)
    pats.set_edge_rest("split", 1, shortening=.2)
    refused("REST_CONFLICT", pats.remove_point, "split", 4)
    pats.set_edge_rest("split", 1, shortening=.1)
    pats.remove_point("split", 4)
    pats.divide("split", [0], parts=3)
    parts = api.data.geometry.read("split")["paths"][0]["edges"]
    assert all(e["shortening"] == np.float32(.1) for e in parts[:3])
    rectangle("sym")
    pats.add_internal_line("sym", [[15, 20], [45, 20]])
    pats.set_edge_rest("sym", 0, path=1, fold_angle_rad=.7)
    pats.symmetry("sym", "Y", "LEFT")
    assert pats.set_edge_rest("sym", 0, path=2, fold_angle_rad=.4, shortening=.15)["updated"] == 4
    assert len(pats.remove_internal_line("sym", 0)["removed_rest_edges"]) == 2
    mesh.rebuild()
    api.sim.prepare()


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use a blank background process")
    register()
    from qmyi import qyapi as api
    mesh = api.data.mesh
    with tempfile.TemporaryDirectory() as directory:
        round_trip(Path(directory))
    disjoint()
    topology()
    print("Rest shape checks passed", flush=True)
