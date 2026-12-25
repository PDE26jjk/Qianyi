"""Check project component edits across real solver sessions in background Blender."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np

if os.environ.get("QY_TEST_EXTENSION"):
    from bl_ext.user_default.Qianyi import qyapi as api
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if os.environ.get("QYDP_PYD_DIR"):
        sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
    import Qianyi
    Qianyi.register()
    from Qianyi import qyapi as api


def reject(call, message):
    try:
        call()
    except api.QyapiError as exc:
        assert message.lower() in str(exc).lower(), str(exc)
        return
    raise AssertionError("Expected rejection: " + message)


def exercise(root):
    api.projects.create("Reload")
    c, g, sim = api.components, api.generators, api.sim
    print("Creating a temporary component library for the solver regression", root, flush=True)
    lib = c.create_library(root, "Regression")
    c.bind(root)
    key = c.scaffold(lib["id"], "piece")["component"]
    c.trust(root)
    g.create(key, {"width": 120.}, name="Front")
    tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
    name = tree.patterns[0].name
    api.patterns.create([[0, 0], [120, 0], [120, 100], [0, 100]], name="Neighbour")
    api.sewings.sew((name, "top"), ("Neighbour", 0), flip=True)
    api.data.mesh.rebuild()
    tree.patterns[1].mesh_object.location.z += .25
    bpy.context.view_layer.update()
    source = root / "piece.py"
    source.write_text(source.read_text(encoding="utf8").replace("200.", "170."), encoding="utf8")
    bpy.context.scene.qmyi.auto_rebuild_mesh = False
    plan = c.preview_update(key)

    def publish():
        return c.reload(key, token=plan["token"])

    initial = sim.prepare()["run_id"]
    api.data.simulation.advance(initial, substeps=1, defer=True)
    reject(publish, "Deferred results")
    api.data.simulation.sync(initial)
    assert sim.start()["live_running"]
    try:
        reject(publish, "Stop simulation")
    finally:
        sim.stop()
    assert not sim.status()["live_running"]
    old = sim.prepare()["run_id"]
    sim.step()
    result = publish()
    assert set(result["instances"][0]["pending_meshes"]) == {name, "Neighbour"}
    assert all(p.mesh_pending for p in tree.patterns)
    assert not sim.status()["prepared"]
    reject(sim.step, "prepare")
    fresh = sim.prepare()["run_id"]
    assert fresh != old and all(not p.mesh_pending for p in tree.patterns)
    reject(lambda: api.data.simulation.advance(old, substeps=1), "binding changed")
    sim.step(2)
    pairs = api.data.sewing.read(0)["pairs"]
    assert len(pairs) > 2
    for i, p in enumerate(tree.patterns):
        xyz = api.data.mesh.read(p.name, ["vertices"])["vertices"]
        assert np.isfinite(xyz).all() and 0 <= pairs[:, i].min() <= pairs[:, i].max() < len(xyz)
    assert abs(tree.patterns[0].bbox[3] - tree.patterns[0].bbox[1] - 170.) < .001
    print("LIBRARY SIMULATION PASS", len(pairs), flush=True)


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    with TemporaryDirectory() as folder:
        exercise(Path(folder) / "lib")
