"""Exercise physical fabric editing and capture in a blank Blender background session."""
import os
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])

import Qianyi
from Qianyi import qyapi as api
from Qianyi.simulation import scene_capture, scene_package


def rejected(fn):
    try:
        fn()
    except api.QyapiError:
        return
    raise AssertionError("Invalid fabric accepted")


def check_pattern_selector(tree):
    pattern = tree.patterns[0]
    props = pattern.mesh_object.qmyi_simulation_props
    bpy.context.view_layer.objects.active = pattern.mesh_object
    assert props.fabric_enum == "0"
    first = props.get_fabric_items()[0]
    assert first[1] == "Default Fabric"
    # Blender borrows the string pointers, so comparing just the text misses a dangling label.
    for _ in range(32):
        item = props.get_fabric_items()[0]
        assert all(a is b for a, b in zip(first[:3], item[:3]))
    api.projects.create_fabric("Lining")
    tree.active_fabric_index = 1
    props.fabric_enum = "1"
    assert pattern.fabric_uuid == tree.fabrics[1].global_uuid
    tree.fabrics[1].name = "\u4e1d\u7ef8"
    assert bpy.types.UILayout.enum_item_name(props, "fabric_enum", "1") == tree.fabrics[1].name
    tree.fabrics[1].name = "Lining"
    pattern.fabric_uuid = next(i for i in range(3) if all(f.global_uuid != i for f in tree.fabrics))
    assert props.fabric_enum == "MISSING"
    pattern.fabric_uuid = -1
    assert props.fabric_enum == "0" and pattern.fabric_uuid == -1
    props.fabric_enum = "0"
    assert bpy.ops.qmyi.convert_fabric(fabric_uuid=tree.fabrics[1].global_uuid) == {"CANCELLED"}
    assert bpy.ops.qmyi.convert_fabric(fabric_uuid=tree.fabrics[0].global_uuid) == {"FINISHED"}
    assert tree.fabrics[0].physical and not tree.fabrics[1].physical
    assert tree.active_fabric_index == 1


def exercise(folder):
    project = api.projects
    project.create("FabricLab")
    tree = next(t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree')
    name = tree.fabrics[0].name
    assert not project.fabric(name)["physical"]
    api.patterns.create([[0, 0], [100, 0], [100, 80], [0, 80]], name="Piece", granularity_mm=10)
    api.sim.configure(solver="PDNewton", parameters=dict(constitutive_model_planar=1,
                      bending_model=2, bending_k=.001, base_spring_stiffness=4000.))
    project.set_fabric(name, stretch=[.5, .4, .25], bending=[.3, .2, .1])
    legacy = scene_capture.collect()
    assert "membrane_n_m" not in legacy["json"]["objects"][0]
    snapshot = project.fabric(name)
    rejected(lambda: project.set_fabric(name, weight=200, stretch=[1.1, .2, .1]))
    rejected(lambda: project.set_fabric(name, bending=[0, .2, .1]))
    rejected(lambda: project.set_fabric(name, flexural_unm=[-1., 2.]))
    rejected(lambda: project.set_fabric(name, membrane_n_m=[100., 0., 3.]))
    rejected(lambda: project.set_fabric(name, membrane_n_m=[100., 200., np.nan]))
    assert project.fabric(name) == snapshot
    check_pattern_selector(tree)
    match = project.convert_fabric(name)
    np.testing.assert_allclose(match["flexural_unm"], [1200., 900.], rtol=1.e-6)
    np.testing.assert_allclose(match["membrane_n_m"], np.array([.4, .5, .25])*13856.4, rtol=1.e-6)
    assert match["physical"]
    project.set_fabric(name, membrane_n_m=[500, 1000, 100], flexural_unm=[25, 200])
    f = tree.fabrics[0]
    np.testing.assert_allclose([f.warp_extension, f.weft_extension], [2., 1.])
    assert f.fabric_view == "DESIGN"
    assert f.stretch_warp < f.stretch_weft and f.bend_warp < f.bend_weft
    f.stretch_warp = 75.
    assert abs(f.warp_extension - .1) < 1.e-5 and f.weft_extension == 1.
    f.bend_weft = 50.
    assert abs(f.flexural_unm[1] - 30.) < 1.e-4 and f.flexural_unm[0] == 25.
    f.fabric_view = "SI"
    assert f.stretch_warp == 75.
    f.warp_extension = 4.
    f.weft_length = 40.
    np.testing.assert_allclose(f.membrane_n_m, [250, 1000, 100])
    np.testing.assert_allclose(f.flexural_unm, [25, 9.80665*100*.4**3], rtol=1.e-6)
    f.weight = 800.
    np.testing.assert_allclose(f.weft_length, 20., atol=.001)
    f.weight = 100.
    swatch = api.sim.prepare(preset="fabric_swatch")
    assert swatch["parameters"]["warm_start"] == 3
    assert abs(swatch["parameters"]["step_h"] - .001) < 1.e-8
    assert "nominal" in api.help("fabric").lower() or "10 N/m" in api.help("fabric")
    api.sim.step(2)
    f.warp_extension = 2.
    rejected(lambda: api.sim.step())
    api.sim.prepare()
    api.sim.step()
    capture = scene_capture.collect()
    scene_package.write(capture, folder)
    assert not scene_package.compare(capture, scene_package.read(folder))
    item = capture["json"]["objects"][0]
    assert abs(item["grain_dir"] - np.pi/2) < 1.e-6
    np.testing.assert_allclose(item["membrane_n_m"], f.membrane_n_m)
    np.testing.assert_allclose(item["flexural_nm"], np.array(f.flexural_unm)*1.e-6, rtol=1.e-6)
    before = project.fabric(name)
    spec = api.garments.export_spec()["document"]
    path = str(folder/"cloth.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert project.fabric(name) == before
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.garments.import_spec(spec)
    assert project.fabric(name) == before
    other = project.create_fabric("Trim", membrane_n_m=[200, 100, 50], flexural_unm=[15, 10])
    assert other["physical"] and other["membrane_n_m"] == [200., 100., 50.]
    print("FABRIC PASS", flush=True)


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    Qianyi.register()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(sys.argv[sys.argv.index("--out")+1]) if "--out" in sys.argv else Path(tmp))
