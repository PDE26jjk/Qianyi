"""Run with Blender --factory-startup --python-exit-code 1 --python tools/probe_agent_garment.py."""
import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_probe_scene as fixture

addon = fixture.import_addon(fixture.ADDON_PATH, "qmyi")
addon.register()
from qmyi import qyapi as api


def refused(code, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except api.QyapiError as exc:
        info = json.loads(json.dumps(exc.as_dict()))
        assert info["code"] == code and info["hint"], info
        return
    raise AssertionError(f"Expected {code}")


def discovery():
    caps = json.loads(json.dumps(api.capabilities()))
    assert all("sewings." + op in caps["calls"] for op in ("add_span", "move_span", "remove_span"))
    assert all("qyapi." + op + "(" in api.help() for op in caps["calls"])
    assert {"arrays","runs","errors","units","garments"} <= set(caps["topics"])
    for topic, tokens in {"arrays":["mesh_signature","LOCAL","WORLD","mm"],
                          "runs":["sync","defer","discard","targets"],
                          "errors":["STALE_RUN","MESH_PENDING"]}.items():
        missing = [word for word in tokens if word not in api.help(topic)]
        assert not missing, (topic, missing)
    assert api.help("qyapi.data.mesh.read").startswith("data.mesh.read(")
    assert json.loads(json.dumps(api.state()))["surface"]["version"] == caps["api_version"]
    refused("UNSUPPORTED_FEATURE", api.capabilities, "contacts")
    refused("UNKNOWN_LABEL", api.patterns.set_handle, "front", "missing", 1)
    print("Discovery:", len(caps["calls"]), caps["backend"]["features"], flush=True)


def identities(tree):
    first = api.refs.describe("front")
    other = api.refs.describe("front_instance")
    assert first["sketch"] == other["sketch"] and first["pattern"] != other["pattern"]
    tree.patterns[0].name = "renamed"
    assert api.refs.resolve(first["pattern"])["name"] == "renamed"
    assert api.patterns.get(first["pattern"])["name"] == "renamed"
    tree.patterns[0].name = "front"
    tree.patterns[2].name = "front"
    refused("AMBIGUOUS_NAME", api.patterns.get, "front")
    assert api.refs.resolve(first["pattern"])["index"] == 0
    tree.patterns[2].name = "back"
    api.patterns.create([[0,0],[100,0],[100,100],[0,100]], name="sample")
    old = api.refs.describe("sample")
    last = old["paths"][0]["edges"][-1]
    split = api.patterns.add_point("sample", 0, [50,0])["split"]
    assert api.refs.resolve(last)["index"] == 4
    assert old["geometry_revision"] != api.refs.describe("sample")["geometry_revision"]
    assert api.patterns.remove_point("sample", 4)["merged"]["removed"] == split[1]
    refused("STALE_REFERENCE", api.refs.resolve, split[1])
    assert api.refs.resolve(last)["index"] == 3
    with tempfile.TemporaryDirectory() as folder:
        filename = os.path.join(folder, "refs.blend")
        bpy.ops.wm.save_as_mainfile(filepath=filename, check_existing=False)
        bpy.ops.wm.open_mainfile(filepath=filename, load_ui=False)
        assert api.refs.resolve(last)["index"] == 3
        assert api.refs.resolve(first["sewings"][0])["index"] == 0
        api.patterns.remove("sample")
        refused("STALE_REFERENCE", api.refs.resolve, last)
    print("Identity round trip passed", flush=True)


def arrays(tree):
    from qmyi.simulation.scene_capture import collect
    mesh = api.data.mesh
    assert mesh.status("front")["pending"]
    refused("MESH_PENDING", mesh.read, "front")
    clean = mesh.status("front_mirror")["mesh_signature"]
    mesh.rebuild()
    assert clean == mesh.status("front_mirror")["mesh_signature"]
    x = mesh.read("front")
    assert x["boundary_indices"].tolist() == list(range(8))
    assert x["vertices"].dtype == np.float32 and x["triangles"].dtype == np.int32
    assert x["adjacency"]["offsets"][-1] == 2 * len(x["edges"])
    x["vertices"][:] = 99.
    one = mesh.read("front", fields=["vertices"], space="WORLD")
    assert "triangles" not in one and "uv" not in one and np.max(one["vertices"]) < 1.
    api.patterns.add_spline_point("front_mirror", 0, [0, -26])
    samples = api.data.geometry.sample("front_mirror", 0, [1., .5, 0.])
    np.testing.assert_allclose(samples["points_mm"], [[20,-20], [0,-26], [-20,-20]], atol=.01)
    mesh.rebuild()
    weld = api.data.sewing.weld_map()
    assert weld["components"][0] == weld["components"][2]
    refused("UNSUPPORTED_FEATURE", api.data.sewing.weld_map, mode="physical")
    np.testing.assert_array_equal(api.data.sewing._roots(4, np.array([[3,2],[1,3],[2,0]])), [0]*4)
    for state, count in [("EXCLUDED", 0), ("SIMULATE", 2)]:  # Toggle a sewn RNA instance.
        api.patterns.set_simulation_state("front", state)
        bound = api.sim.prepare()
        cap = collect()
        assert len(api.data.sewing.read_many()) == 2
        assert len(api.data.sewing.read_many(active=True)) == bound["sewings"] == count
        assert [v["object"] for v in bound["participants"]] == [v["name"] for v in cap["json"]["objects"]]
        assert api.sim.status()["run_id"] == bound["run_id"]
        assert bound["stitches"] == cap["json"]["summary"]["stitch_count"]
        json.dumps(bound)
    api.sim.reset()
    print("Array and participation checks passed", flush=True)


def attributes():
    mesh, pins, mapping = api.data.mesh, api.data.constraints, api.data.mapping
    a, b = mesh.read_many(["front", "back"], space="WORLD")
    pos = a["vertices"] + [0., .02, .03]
    change = {"owner": a["owner"], "mesh_signature": a["mesh_signature"],
              "vertices": pos, "space": "WORLD"}
    second = dict(change, owner=b["owner"], mesh_signature=b["mesh_signature"])
    refused("MESH_SIGNATURE_MISMATCH", mesh.write_many, [change, dict(second, mesh_signature="old")])
    refused("INVALID_ARRAY", mesh.write_many, [change, dict(second, vertices=pos*np.nan)])
    refused("INVALID_TRANSFORM", mesh.write_many, [change, dict(second, matrix_world=np.zeros((4,4)))])
    np.testing.assert_array_equal(mesh.read("front", space="WORLD")["vertices"], a["vertices"])
    reflected = np.diag([-1.,1.,1.,1.])
    reflected[:3,3] = [.1,.2,.3]
    mesh.write(a, matrix_world=reflected, vertices=pos, uv=a["uv"]+.25)
    result = mesh.read("front", space="WORLD")
    np.testing.assert_allclose(result["vertices"], pos, atol=1e-6)
    np.testing.assert_allclose(result["uv"], a["uv"]+.25)
    np.testing.assert_array_equal(result["material_xy"], a["material_xy"])
    pins.set_weights(a, fixed={"indices":[0], "weights":[1.]}, attached=np.ones(a["vertex_count"]))
    refused("INVALID_INDICES", pins.set_weights, a, fixed={"indices":[-1],"weights":[1.]})
    fixed = pins.read("front")["fixed"]
    assert fixed.sum() == 1 and pins.read("front")["attached"].min() == 1
    target = np.array([[2.,1.],[0.,0.],[40.,0.]])
    plan = mapping.build(a, target)
    assert plan["valid"].tolist() == [True,True,False]
    refused("OUTSIDE_MATERIAL", mapping.apply, plan, a, a["uv"])
    plan = mapping.build(a, target, outside="project")
    np.testing.assert_allclose(plan["distance_mm"], [0,0,20], atol=.0001)
    field = a["material_xy"] * 2 + 3
    np.testing.assert_allclose(mapping.apply(plan,a,field), [[7,5],[3,3],[43,3]], atol=.0001)
    refused("MESH_SIGNATURE_MISMATCH", mapping.apply, plan,
            dict(a, material_xy=a["material_xy"][::-1],
                 triangles=len(field)-1-a["triangles"]), field)
    fine = mapping.build(a, np.vstack((a["material_xy"],target[:2])))
    assert mapping.apply(fine,a,fixed,pins=True).sum() == 1
    owner = api.patterns.create([[0,0],[120,0],[120,140],[0,140]], name="sleeve")["ref"]
    original = mesh.read(owner)
    mask = np.zeros(original["vertex_count"])
    mask[0] = 1
    pins.set_weights(original, fixed=mask, attached=np.ones_like(mask))
    api.patterns.set_granularity(owner, 8.)
    mesh.rebuild()
    denser = mesh.read(owner)
    assert denser["vertex_count"] > len(mask)
    refused("MESH_SIGNATURE_MISMATCH", mesh.write, original, vertices=original["vertices"])
    groups = pins.read(owner)
    assert groups["fixed"].sum() == 1 and groups["attached"].min() == 1
    xy = original["material_xy"]
    curved = np.column_stack((np.cos(xy[:,0]/90), np.sin(xy[:,0]/90), xy[:,1]/1000))
    transfer = mapping.build(original, denser["material_xy"], outside="project")
    mesh.write(denser, vertices=mapping.apply(transfer, original, curved))
    assert np.isfinite(mesh.read(owner)["vertices"]).all()
    api.patterns.remove("sleeve")
    print("Guarded writes and mapping passed", flush=True)


def exchange():
    import re
    from copy import deepcopy
    docpath = Path(__file__).resolve().parents[1]/"docs"/"garment-v1.md"
    docs = [json.loads(text) for text in re.findall(r"```json\n(.*?)```", docpath.read_text(encoding="utf8"), re.S)]
    base = api.garments.export_spec()["document"]
    bad = deepcopy(base)
    bad["sewings"].append(dict(base["sewings"][0], id="conflict"))
    def snapshot():
        return (len(bpy.data.node_groups), len(bpy.data.objects), len(bpy.data.meshes),
                api.state()["active_project"])
    before = snapshot()
    refused("INVALID_SEAM", api.garments.import_spec, bad, name="Rejected")
    assert snapshot() == before
    refused("INVALID_GARMENT", api.garments.import_spec, {"format":"scene"})
    minimal = api.garments.import_spec(docs[0], name="From JSON")
    assert minimal["requested"] == minimal["accepted"]
    doc = docs[1]
    for panel in doc["patterns"]:  # Independent external IDs sharing one display name.
        panel.update(name="Piece", source=dict(format="native", version="1", id=panel["id"], type="panel"))
    refused("NAME_CONFLICT", api.garments.import_spec, doc, name="Conflicting")
    report = api.garments.import_spec(doc, name="Two", rename=True)
    assert len(report["conversions"]) == 1 and report["requested"] == report["accepted"]
    assert api.data.sewing.read(0)["b"]["sections"][0]["reverse"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"design.json"
        path.with_suffix(".npz").write_bytes(b"ignored")
        api.garments.save(path)
        first = json.loads(path.read_text(encoding="utf8"))
        api.garments.load(path, name="Reload")
        again = api.garments.export_spec()["document"]
        for left, right in zip(first["patterns"], again["patterns"]):  # Matrix decomposition is float32.
            np.testing.assert_allclose(left.pop("matrix_world"), right.pop("matrix_world"), atol=1e-6, rtol=0)
        for key in ("patterns","sketches","sewings","fabrics"):
            assert first[key] == again[key], key
        assert [p["source"]["id"] for p in again["patterns"]] == ["outer","lining"]
    api.projects.create("Generated")
    api.generators.create("square", {"top_bow": 20})
    report = api.garments.export_spec()
    assert "generator_links" in report["omissions"]
    api.garments.import_spec(report["document"], name="Resolved")
    assert not api.patterns.list()["patterns"][0]["generated"]
    print("Native exchange passed", flush=True)


def editing():
    import re
    path = Path(__file__).resolve().parents[1]/"docs"/"garment-v1.md"
    doc = json.loads(re.findall(r"```json\n(.*?)```",path.read_text(encoding="utf8"), re.S)[1])
    sk = doc["sketches"][0]
    api.projects.create("Tools")
    api.projects.create_fabric("cotton", weight=115)
    a = dict(sketch=sk, name="A", fabric="cotton")
    refused("INVALID_REQUEST",api.patterns.create_many,[a,dict(a,name="B",fabric="none")])
    assert not api.patterns.list()["patterns"]
    api.patterns.create_many([a,dict(a,name="B")])
    spec = api.patterns.export_spec("A")["sketch"]
    spec["outline"]["vertices"][0][0] -= 10
    api.patterns.update_spec("A",spec)
    assert abs(api.patterns.measure("A")["area_mm2"]-41000)<.1
    def side(name, edges):
        return dict(pattern=name,spans=[dict(path="outline",start=[e,0],end=[e,1])
                                        for e in edges])
    left, right = side("A",["bottom","right"]), side("B",["left","bottom","right"])
    ref = api.sewings.create(left,right)
    api.data.mesh.rebuild()
    assert api.sewings.measure(0)["stitch_count"] > 10
    assert api.data.sewing.read(ref)["a"]["sections"][-1]["span"] == 1
    api.sewings.reverse(0,2)
    api.data.mesh.rebuild()
    assert api.data.sewing.read(ref)["b"]["sections"][0]["reverse"]
    api.sewings.replace_side(0,2,right)
    api.data.mesh.rebuild()
    refused("INVALID_SEAM",api.sewings.replace_side,0,2,left)
    assert not api.data.sewing.read(ref)["b"]["sections"][0]["reverse"]
    for k in ("divide","corner","fan","offset","cut","merge"):  # Independent editor cases.
        api.patterns.create([[0,0],[120,0],[120,100],[0,100]],name=k,granularity_mm=10)
    assert api.patterns.divide("divide",[0],parts=3)["lengths"] == [40.]*3
    assert len(api.patterns.corner("corner",[0],12)["corner_uuids"]) == 1
    assert abs(api.patterns.fan("fan",[0,0],[120,100],.2)["added_area_mm2"]-2440)<.1
    assert len(api.patterns.offset("offset",[0],10)["lines"]) == 1
    api.patterns.add_internal_line("cut",[[-10,50],[140,50]])
    halves = api.patterns.cut("cut",0,sew=True)
    np.testing.assert_allclose(halves["areas"], [6000.,6000.], atol=.01)
    assert len(api.patterns.merge("merge",[0,1])["removed_edges"]) == 1
    print("Editing checks passed",flush=True)


def motion():
    dyn, mesh = api.data.simulation, api.data.mesh
    mesh.rebuild()
    snapshot = mesh.read("front")
    api.data.constraints.set_weights(snapshot,fixed={"indices":[0],"weights":[1.]},
                                     attached=np.zeros(snapshot["vertex_count"]))
    mirror = mesh.read("front_mirror", space="WORLD")
    anchor = mirror["vertices"][0]
    xyz = np.array([[-.5,-.5,0],[.5,-.5,0],[0,.5,0]]) + anchor
    body = bpy.data.meshes.new("Motion")
    body.from_pydata(xyz.tolist(),[],[(0,1,2)])
    body.update()
    bpy.context.collection.objects.link(bpy.data.objects.new("Hook",body))
    dyn.register_collider("Hook")
    api.data.constraints.set_weights(mirror,attached={"indices":[0],"weights":[1.]})
    api.poses.save("before")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"motion.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False)
        mesh.rebuild()
        assert api.poses.names() == ["before"]
        x=mesh.read("front")["vertices"]
        for pa in (0.,2.):  # Independent starting poses.
            api.poses.restore("before")
            api.patterns.set_pressure("front",pa)
            np.testing.assert_allclose(mesh.read("front")["vertices"],x,atol=1e-6)
            cfg=api.sim.prepare(step_h=.0024)
            run=cfg["run_id"]
            row=next(v for v in cfg["participants"] if v["object"]=="front")
            cube=cfg["participants"][-1]
            refused("MESH_SIGNATURE_MISMATCH",dyn.advance,run,substeps=1,
                    targets=[dict(cube,mesh_signature="bad",vertices=xyz)])
            refused("UNSUPPORTED_FEATURE",dyn.read,run,"contacts")
            moved=x+[.003,0,0]
            out=dyn.advance(run,duration_s=1/24,targets=[dict(cube,vertices=xyz+[.003,0,0]),
                            dict(row,vertices=moved)],defer=True,sample_every=6)
            assert out["substeps"]==18 and len(out["samples"])==3 and out["stop_reason"]=="completed"
            np.testing.assert_allclose(out["targets"][cube["index"]],xyz+[.003,0,0],atol=1e-6)
            refused("UNSYNCED_RESULTS",api.sim.prepare)
            refused("UNSYNCED_RESULTS",api.patterns.set_pressure,"front",8.)
            refused("UNSYNCED_RESULTS",mesh.write,mesh.read("front"),vertices=x)
            np.testing.assert_allclose(mesh.read("front")["vertices"],x,atol=1e-6)
            direct=dyn.read(run)["vertices"]
            i=row["vertex_offset"]
            np.testing.assert_allclose(direct[i],moved[0],atol=1e-6)
            dyn.sync(run)
            assert api.sim.inspect(intersections=False)["max_fixed_drift_mm"] < .001
            np.testing.assert_allclose(mesh.read("front")["vertices"],direct[i:i+len(x)],atol=1e-6)
            np.testing.assert_allclose(mesh.read("front_mirror",space="WORLD")["vertices"][0],
                                       anchor+[.003,0,0],atol=1e-6)
            eager=dyn.advance(run,substeps=1,sample_every=1)
            np.testing.assert_allclose(mesh.read("front")["vertices"],
                                       eager["samples"][0]["vertices"][i:i+len(x)],atol=1e-6)
        api.poses.restore("before")
        refused("STALE_RUN",dyn.advance,run,substeps=1)
        api.patterns.set_granularity("back",8.)
        mesh.rebuild()
        before=mesh.read("front")["vertices"]
        refused("MESH_SIGNATURE_MISMATCH",api.poses.restore,"before")
        np.testing.assert_array_equal(mesh.read("front")["vertices"],before)
    print("Motion and pose checks passed",flush=True)


def diagnostics():
    d = api.data.diagnostics
    xyz = np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1]],dtype=float)
    faces = np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]],np.int32)
    close = d._closure(xyz,faces,np.arange(4))
    assert close["oriented"] and abs(close["virtual_signed_volume_m3"] - 1/6) < 1e-9
    assert not d._closure(xyz,faces[:-1],np.arange(4))["closed"]
    verts = np.array([[0,0,0],[1,0,0],[0,1,0],[.2,.2,-1],[.2,.2,1],[.3,.3,1]])
    tri = np.arange(6).reshape(2,3)
    assert len(d._surface(verts,tri,np.arange(6),True)[1]) == 1
    assert len(d._surface(verts,tri,np.array([0,1,2,0,4,5]),True)[1]) == 0
    data = d.inspect()
    panels = api.data.mesh.read_many(space="WORLD")
    gaps, strains = [], []
    for row in api.data.sewing.read_many():  # Recompute from the independently read arrays.
        a,b = row["pairs"].T
        x,y = [next(p["vertices"] for p in panels if p["name"]==row[side]["name"]) for side in ("a","b")]
        gaps.extend(np.linalg.norm(x[a]-y[b],axis=1)*1000)
    for p in panels:  # Per-mesh comparison using rest positions.
        a,b = p["edges"].T
        x,y = p["vertices"],p["rest_vertices"]
        strains.extend(abs(np.linalg.norm(x[a]-x[b],axis=1)/np.linalg.norm(y[a]-y[b],axis=1)-1))
    np.testing.assert_allclose(data["summary"]["max_gap_mm"],max(gaps),atol=.0001)
    np.testing.assert_allclose(data["summary"]["strain_p99"],np.percentile(strains,99),atol=1e-6)
    peak = data["summary"]["worst_strain"]
    panel = next(p for p in panels if p["owner"] == peak["owner"])
    assert panel["name"] == peak["name"] and panel["mesh_signature"] == peak["mesh_signature"]
    np.testing.assert_array_equal(panel["edges"][peak["edge"]], peak["vertices"])
    np.testing.assert_allclose(abs(peak["strain"]), max(strains), atol=1.e-5)
    np.testing.assert_allclose(peak["length_mm"] / peak["rest_mm"] - 1., peak["strain"], atol=1.e-6)
    gap = data["summary"]["worst_gap"]
    seam = api.data.sewing.read(gap["ref"])
    assert seam["index"] == gap["index"]
    for side, index in zip(("a", "b"), seam["pairs"][gap["pair_index"]]):
        assert gap[side]["vertex"] == index
        for key in ("owner", "name", "mesh_signature"):
            assert gap[side][key] == seam[side][key]
    np.testing.assert_allclose(gap["gap_mm"], max(gaps), atol=.0001)
    json.dumps(data["summary"], allow_nan=False)
    print("Geometry diagnostics passed",flush=True)


def isolated_outlier():
    api.projects.create("Outlier")
    api.patterns.create([[0, 0], [400, 0], [400, 400], [0, 400]],
                        name="Swatch", granularity_mm=12)
    mesh = api.data.mesh
    mesh.rebuild()
    row = mesh.read("Swatch", ["material_xy"], space="WORLD")
    xy = row["material_xy"]
    point = int(np.argmin(np.linalg.norm(xy - xy.mean(axis=0), axis=1)))
    xyz = np.column_stack((xy * .001, np.zeros(len(xy))))
    xyz[point, 2] = .12
    mesh.write(row, matrix_world=np.eye(4), vertices=xyz)
    info = api.sim.inspect(intersections=False)
    assert info["worst_gap"] is None and info["max_gap_mm"] is None
    assert info["strain_p99"] < .001
    peak = info["worst_strain"]
    assert peak["name"] == "Swatch" and point in peak["vertices"]
    assert peak["strain"] > 3. and peak["length_mm"] >= 120.
    print("Isolated edge spike", info["strain_p99"], peak, flush=True)


project = fixture.build_fixture()
discovery()
arrays(project)
diagnostics()
attributes()
identities(project)
motion()
exchange()
editing()
isolated_outlier()
