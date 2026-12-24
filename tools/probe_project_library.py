"""Run in Blender 5.2 with --factory-startup and QYDP_PYD_DIR. Uses disposable files only."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import time

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
import Qianyi
from Qianyi import qyapi as api
from Qianyi import project_generation as generation

c = api.components
g = api.generators


def rejects(call, fragment=""):
    try:
        call()
    except Exception as exc:
        assert fragment in str(exc), str(exc)
    else:
        raise AssertionError(f"Expected rejection: {fragment}")


def test(root):
    api.projects.create("Wardrobe")
    assert not c.libraries()["bound"]
    # A legacy unqualified generator must work independently of later project roots.
    legacy = g.create("square", {"width": 315.}, name="Legacy")
    assert legacy["parameters"]["width"] == 315.
    g.remove("Legacy")
    rejects(lambda: c.create_library("//Foo", "Forbidden"))
    for name in ("A", "B"):  # Separate explicit temporary libraries.
        path = root / name
        print("Creating", path, "for component regression tests", flush=True)
        rec = c.create_library(path, name)
        c.bind(path)
        c.scaffold(rec["id"], "square")
        rejects(lambda: c.scaffold(rec["id"], "square"))
    first, second = c.libraries()["bound"]
    marker = root/"executed"
    source_a = root/"A"/"square.py"
    source_a.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + source_a.read_text())
    c.bind(root/"A", relink=first)
    c.list(project="Wardrobe")
    assert not marker.exists()
    rejects(lambda: c.build(first+":square"), "Trust")
    assert not marker.exists()
    manifest = root/"A"/"qianyi.json"
    doc = json.loads(manifest.read_text())
    row = doc["components"][0]
    row["file"] = "../B/square.py"
    manifest.write_text(json.dumps(doc))
    rejects(lambda: c.bind(root/"A"), "Outside")
    row.update(file="square.py", helpers=["helper.py"])
    helper = root/"A"/"helper.py"
    helper.write_text("W = 301")
    manifest.write_text(json.dumps(doc))
    source_a.write_text(source_a.read_text()+"\nfrom .helper import W\nSCHEMA['params']['width']['default']=float(W)\n")
    c.trust(root/"A")
    c.trust(root/"B")
    assert c.build(first+":square")["params"]["width"] == 301
    assert c.build(second+":square")["params"]["width"] == 300
    assert c.build("global:square")["params"]["width"] == 300
    marker.unlink()
    helper.write_text("W = 302")
    assert c.build(first+":square")["params"]["width"] == 302
    marker.unlink()
    c.trust(root/"A", enable=False)
    rejects(lambda: c.build("square", project="Wardrobe"), "qualified")
    from Qianyi.patternlib import registry
    from Qianyi.ui.panels import gc_cache
    from types import SimpleNamespace
    registry.register(SimpleNamespace(COMPONENT_ID="skirt", SCHEMA={"params": {}}, LABEL="Personal"), "user")
    entry = c.scaffold(first, "skirt", template="knife_pleats")
    key = entry["component"]
    source = Path(entry["file"])
    original = source.read_text()
    rejects(lambda: c.build(key), "Trust")
    c.trust(root/"A")
    rejects(lambda: c.info("skirt", project="Wardrobe"), "qualified")
    assert c.info("global:skirt")["source"] == "user"
    print("BUILD", c.build(key)["params"], flush=True)
    tree = generation.library.target("Wardrobe")
    rows = gc_cache.refresh(tree)
    tokens = [gc_cache.key(tree, item) for item in rows]
    assert len(tokens) == len(set(tokens))
    for i, n in enumerate([16, 24, 32, 16]):  # Real linked panel sweep.
        start = time.perf_counter()
        if i == 0:
            g.create(key, dict(count=n), name="One")
            ids = [p.global_uuid for p in tree.patterns]
            refs = api.refs.describe("Skirt")
            preserved = [refs["paths"][0]["edges"][0], refs["paths"][1]["ref"],
                         refs["paths"][1]["edges"][0], *refs["sewings"]]
        else:
            g.set_params("One", dict(count=n))
        print("SWEEP", n, time.perf_counter()-start, flush=True)
        assert ids == [p.global_uuid for p in tree.patterns]
        for ref in preserved:  # Named paths, edges and seams survive regeneration.
            api.refs.resolve(ref)
        assert len(tree.patterns[0].internal_lines) == 2*n
        assert len(tree.sewings) == 3 and len(tree.sketches) == 2
        from types import SimpleNamespace
        sys.path.insert(0, str(ROOT/"tools"))
        from probe_pleated_skirt import audit
        opts = SimpleNamespace(out=root, height=600., depth=10., single=False)
        xy = [api.data.mesh.read(p.name, ["material_xy"]) for p in tree.patterns]
        pairs = api.data.sewing.read(0)["pairs"]
        audit(opts, n, 720/n+20, (720/n-10)*.5, *xy, pairs)
        assert abs(xy[0]["material_xy"][:, 0].max() - (720+20*n)) < .001
        assert abs(xy[1]["material_xy"][:, 0].max() - 720) < .001
        assert not tree.patterns[0].mesh_pending
        assert not api.sim.status()["live_running"]
        g.arrange("One")
        cloth, band = [api.data.mesh.read(p.name, ["vertices","material_xy"], space="WORLD")
                       for p in tree.patterns]
        from probe_pleated_skirt import initial
        opts.count, opts.waist, opts.placement, opts.seed = n, 720., "guide", 3.
        for j, mesh in enumerate((cloth, band), 1):  # Both initial placements use mm.
            expected = initial(opts, mesh["material_xy"], 720/n+20, j == 1)
            np.testing.assert_allclose(mesh["vertices"]*1000, expected, atol=.001)
            a, b = api.data.sewing.read(j)["pairs"].T
            np.testing.assert_array_equal(mesh["vertices"][a], mesh["vertices"][b])
        np.testing.assert_array_equal(cloth["vertices"][pairs[:, 0]], band["vertices"][pairs[:, 1]])
    # Reproduce a file authored headlessly and drawn with lazy straight handles.
    gen = tree.generators[0]
    gen.managed_digest = generation.signature(tree, gen, legacy="cold")
    for line in tree.patterns[0].internal_lines:  # Read-only tools materialize VECTOR handles.
        for e in line.edges:
            _ = e.handle1, e.handle2
    assert gen.managed_digest != generation.signature(tree, gen, legacy="raw")
    assert generation.unchanged(tree, gen)
    crease = tree.patterns[0].internal_lines[0].edges[0]
    angle = crease.fold_angle
    crease.fold_angle = angle * .5
    rejects(lambda: g.set_params("One", {"count": 24}), "Owned geometry")
    crease.fold_angle = angle
    gen.params[0].value_int = 24
    assert gen.values()["count"] == 24 and gen.managed_digest.startswith("v2:")
    run = tree.sewings[0].side1.spans[0]
    run.reverse = not run.reverse
    rejects(lambda: g.set_params("One", {"count": 16}), "Owned geometry")
    run.reverse = not run.reverse
    g.set_params("One", {"count": 16})
    g.create(key, dict(count=24), name="Two")
    source.write_text(original + "\nSCHEMA['params']['test'] = dict(type='int', default=7)\n")
    plan = c.preview_update(key)
    start = time.perf_counter()
    applied = c.reload(key, token=plan["token"])
    print("BATCH seconds", time.perf_counter()-start, flush=True)
    assert plan["instances"] == applied["instances"]
    assert [p.values()["count"] for p in tree.generators] == [16, 24]
    assert [p.values()["test"] for p in tree.generators] == [7, 7]
    assert not marker.exists()
    rejects(lambda: g.set_params("One", {"count": 96}), "Pitch")
    assert tree.generators[0].values()["count"] == 16
    test_batch(tree, source, key, root)
    test_portability(root, first, marker, key)
    print("PASS", flush=True)


def test_batch(tree, source, key, root):
    base = source.read_text()
    source.write_text(base + "\nSCHEMA['params']['count']['max']=20\n")
    rejects(lambda: c.preview_update(key), "Two")
    source.write_text(base + "\nSCHEMA['params'].pop('test')\n")
    rejects(lambda: c.preview_update(key), "migration")
    c.preview_update(key, migrate={"test": None})
    source.write_text(base.replace("2.5 if", "2.4 if"))
    token = c.preview_update(key)["token"]
    g.set_params("One", {"height": 570.})
    rejects(lambda: c.reload(key, token=token), "stale")
    assert tree.patterns[0].internal_lines[0].edges[0].fold_angle == 2.5
    p = tree.patterns[0]
    p.anchor, p.grain_dir, p.collision_layer = (10., 90.), .4, 2
    assignments = tuple(p.anchor), p.grain_dir, p.collision_layer, p.fabric_uuid

    def snapshot():
        return (tree.applied_sources, [generation.signature(tree, gen) for gen in tree.generators],
                [gen.values() for gen in tree.generators],
                [(p.mesh_signature, p.mesh_pending, len(p.geo_points), p.mesh_object.data.as_pointer())
                 for p in tree.patterns],
                [api.data.mesh.read(p.name, ["vertices"])["vertices"].tobytes() for p in tree.patterns])

    prior = snapshot()
    # Force a material-space topology change before an injected late failure.
    source.write_text(source.read_text().replace("h, folds),", "h+50, folds),").replace(
        "(float(u), h)", "(float(u), h+50)"))
    plan = c.preview_update(key)
    assert snapshot() == prior
    with patch.object(api.sim._session, "unsynced", True):
        rejects(lambda: c.reload(key, token=plan["token"]), "Deferred results")
    with patch.object(api.sim._session, "mode", api.sim.MODE_STEPPING):
        rejects(lambda: c.reload(key, token=plan["token"]), "Stop simulation")
    assert snapshot() == prior
    old = generation.parameters
    def fail(gen, record, values):
        old(gen, record, values)
        if gen.name == "Two" and record["revision"] == plan["revision"]:
            raise ValueError("late failure")
    with patch.object(generation, "parameters", fail):
        rejects(lambda: c.reload(key, token=plan["token"]), "late failure")
    assert snapshot() == prior
    api.data.sewing.read_many()
    assert len(tree.sketches) == 4
    api.patterns.create([[0,0],[100,0],[100,100],[0,100]], name="Extra")
    api.sewings.sew(("Band", "top0"), ("Extra", 0), flip=True)
    rejects(lambda: c.reload(key, token=plan["token"]), "stale")
    source.write_text(base.replace('f"top{i}"', 'f"hem{i}"').replace("2.5 if", "2.4 if"))
    rejects(lambda: c.preview_update(key), "external seam")
    source.write_text(base.replace("2.5 if", "2.4 if"))
    bpy.context.scene.qmyi.auto_rebuild_mesh = False
    plan = c.preview_update(key)
    result = c.reload(key, token=plan["token"])
    assert "Extra" in result["instances"][0]["pending_meshes"]
    assert tree.sewings[-1].side1.spans[0].line1.name == "top0"
    assert tree.sewings[-1].side2.spans[0].reverse
    p = tree.patterns[0]  # Adding the external panel may relocate the RNA collection.
    assert assignments == (tuple(p.anchor), p.grain_dir, p.collision_layer, p.fabric_uuid)
    assert len(tree.sewings) == 7
    api.data.mesh.rebuild()
    bpy.context.scene.qmyi.auto_rebuild_mesh = True
    api.data.sewing.read_many()
    api.patterns.copy("Skirt", mirror=True)
    g.set_params("One", {"count": 24})
    assert len(tree.patterns[-1].internal_lines) == 48 and tree.patterns[-1].is_mirror
    assert tree.patterns[0].sketch_uuid == tree.patterns[-1].sketch_uuid
    original, mirrored = [api.data.mesh.read(p.name, ["angles"])["angles"]
                          for p in (tree.patterns[0], tree.patterns[-1])]
    print("MIRROR", np.unique(original, return_counts=True), np.unique(mirrored, return_counts=True))
    np.testing.assert_array_equal(np.sort(original), np.sort(mirrored))
    assert np.count_nonzero(original) > 0
    tree.generators[0].params[0].value_int = 16
    assert len(tree.patterns[0].internal_lines) == 32
    print("BATCH PASS", flush=True)


def test_portability(root, first, marker, key):
    home, other = root/"home", root/"other"/"deep"
    home.mkdir()
    other.mkdir(parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(home/"test.blend"))
    c.bind(root/"A")
    tree = generation.library.target("Wardrobe")
    tree.component_libraries.move(0, 1)
    assert c.libraries()["bound"][1] == first
    assert tree.component_libraries[first].root.startswith("//")
    bpy.ops.wm.save_as_mainfile(filepath=str(other/"test.blend"))
    moved = root/"relocated"
    moved.mkdir()
    copy = moved/"test.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(copy), copy=True)
    assert Path(c.info(key)["path"]) == root/"A"
    # Copy only known files, preserving the relative layout.
    import shutil
    duplicate = root/"copy"
    (duplicate/"relocated").mkdir(parents=True)
    (duplicate/"A").mkdir()
    for name in ("qianyi.json", "helper.py", "square.py", "skirt.py"):
        shutil.copyfile(root/"A"/name, duplicate/"A"/name)
    shutil.copyfile(copy, duplicate/"relocated"/copy.name)
    bpy.ops.wm.open_mainfile(filepath=str(duplicate/"relocated"/copy.name))
    assert Path(c.info(key)["path"]) == duplicate/"A"
    assert c.info(key)["status"] == "untrusted"
    bpy.ops.wm.open_mainfile(filepath=str(other/"test.blend"))
    assert not marker.exists()
    assert Path(c.info(key)["path"]) == root/"A", c.info(key)
    assert g.get("One")["parameters"]["count"] == 16
    g.arrange("One")
    g.set_params("One", {"count": 24})
    api.projects.create("Other")
    rejects(lambda: c.create_library(root/"new", "new"), "Choose a project")
    assert not (root/"new").exists()
    c.bind(root/"A", project="Other")
    assert len(c.libraries()["libraries"]) == 2
    g.create(key, dict(count=32), name="Other", project="Other")
    rev = g.get("Other", "Other")["revision"]
    g.detach("Two", "Wardrobe")
    source = root/"A"/"skirt.py"
    source.write_text(source.read_text()+"\n# updated\n")
    plan = c.preview_update(key, project="Wardrobe")
    assert len(plan["instances"]) == 1
    c.reload(key, project="Wardrobe", token=plan["token"])
    assert g.get("Other", "Other")["revision"] == rev
    source.write_text(source.read_text().replace('for name in ("Skirt", "Band"):', 'for name in ("Band",):'))
    plan = c.preview_update(key, project="Other")
    c.reload(key, project="Other", token=plan["token"])
    assert len(api.sewings.list(project="Other")["sewings"]) == 2
    (root/"A").rename(root/"Relink")
    assert c.info(key, project="Wardrobe")["status"].startswith("unavailable")
    c.bind(root/"Relink", relink=first, project="Wardrobe")
    assert not marker.exists() and not next(b for b in c.libraries()["libraries"] if b["id"] == first)["trusted"]
    g.detach("Other", "Other")
    assert len(api.patterns.list(project="Other")["patterns"]) == 2


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    (ROOT/"build"/"gc-tests").mkdir(exist_ok=True, parents=True)
    Qianyi.register()
    with tempfile.TemporaryDirectory(dir=ROOT/"build"/"gc-tests") as scratch:
        test(Path(scratch))
