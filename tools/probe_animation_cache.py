"""Background Blender test for recorded segments, disk reopen and checkpoint replay."""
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
from Qianyi.simulation.simulation_manager import simulation_manager as m


def make():
    api.projects.create("Animation")
    api.patterns.create([[0, 0], [130, 0], [130, 100], [0, 100]], name="Moving", granularity_mm=12.)
    scene = bpy.context.scene
    tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
    obj = tree.patterns[0].mesh_object
    obj.location.z = 1.
    scene.render.fps = 25
    api.sim.configure(solver="PDNewton", step_h=.004, parameters=dict(ground=False))
    scene.qmyi.solver.apply_on_start = True
    opt = scene.qmyi.simulation
    opt.animation_use_solver_step = True
    opt.record_frame_cache = True
    opt.checkpoint_interval = 5
    opt.disk_frame_cache = True
    bpy.context.view_layer.update()


def run(folder):
    make()
    file = str(folder/"cache.blend")
    bpy.ops.wm.save_as_mainfile(filepath=file)
    scene = bpy.context.scene
    opt = scene.qmyi.simulation
    scene.frame_set(1)
    opt.simulation_with_animation = True
    assert m.running, m.contact_error
    store = m.track(scene)
    for f in range(2, 16):  # Sequential background callbacks.
        scene.frame_set(f)
        assert m.running, m.contact_error
    opt.simulation_with_animation = False
    assert store.restart_frame(15) == 15
    assert store.read(15, restore=True)[4]
    baseline = {f: store.read(f)[3].copy() for f in store.index}
    assert list(sorted(baseline)) == list(range(1, 16))
    assert store.restart_frame(9) == 6
    bpy.ops.wm.open_mainfile(filepath=file)
    scene = bpy.context.scene
    opt = scene.qmyi.simulation
    store = m.track(scene)
    assert len(store.index) == 15
    scene.frame_set(9)
    opt.play_frame_cache = True
    pattern = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree").patterns[0]
    def read():
        return pattern.mesh_object.qmyi_simulation_props.get_simulation_vertices().ravel()
    np.testing.assert_array_equal(read(), baseline[9])
    m.resume_cache(scene)
    assert m.running and not opt.play_frame_cache
    error = []
    for f in range(9, 16):  # Include the catch-up boundary.
        if f > 9:
            scene.frame_set(f)
        assert m.running, m.contact_error
        error.append(np.max(abs(read()-baseline[f]))*1000)
        if f == 10:
            assert store.index[11].stale and store.index[15].stale
    opt.simulation_with_animation = False
    print("RESUME mm", error, flush=True)
    assert max(error)<.05
    for f in range(1, 10):  # The prefix must remain byte-identical.
        np.testing.assert_array_equal(store.read(f)[3], baseline[f])
    scene.frame_set(40)
    opt.simulation_with_animation = True
    scene.frame_set(41)
    opt.simulation_with_animation = False
    assert store.bands == ((1, 15, False), (40, 41, False)), store.bands
    scene.frame_set(-5)
    opt.simulation_with_animation = True
    scene.frame_set(-4)
    scene.frame_set(5)
    assert not m.running and not opt.simulation_with_animation
    assert len(store.index) == 19
    assert store.restart_frame(-4) == -4
    np.testing.assert_array_equal(store.read(5)[3], baseline[5])
    # Unrecorded solves must leave the two ends and all overwritten samples intact.
    scene.frame_set(1)
    opt.record_frame_cache = False
    opt.simulation_with_animation = True
    scene.frame_set(2)
    opt.simulation_with_animation = False
    np.testing.assert_array_equal(store.read(2)[3], baseline[2])
    opt.record_frame_cache = True
    scene.frame_set(5)
    previous = read().copy()
    api.patterns.create([[200, 0], [260, 0], [260, 80], [200, 80]], name="Extra")
    pattern = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree").patterns[0]
    opt.play_frame_cache = True
    assert not opt.play_frame_cache and "topology" in m.cache_notice
    np.testing.assert_array_equal(read(), previous)
    assert all(flag == 2 for _, _, flag in m.visible_bands(store))
    scene.frame_set(50)
    opt.simulation_with_animation = True
    scene.frame_set(51)
    opt.simulation_with_animation = False
    assert store.read(51)[3].size > baseline[5].size
    assert m.visible_bands(store)[-1] == (50, 51, 0)
    api.patterns.remove(["Extra"])
    assert m.visible_bands(store)[-1] == (50, 51, 2)
    scene.frame_set(5)
    opt.play_frame_cache = True
    np.testing.assert_array_equal(read(), baseline[5])
    opt.play_frame_cache = False
    pattern = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree").patterns[0]
    fabric = pattern.fabric
    old = fabric.weight
    fabric.weight = old + 1.
    try:
        m.resume_cache(scene)
    except ValueError as exc:
        assert "changed" in str(exc), str(exc)
    else:
        raise AssertionError("Changed material accepted")
    assert not m.running and scene.frame_current == 5
    np.testing.assert_array_equal(read(), baseline[5])
    fabric.weight = old
    # Force a driver mismatch between the checkpoint and target. The failed
    # replay must restore both the current scene time and the displayed cloth.
    original = pattern.mesh_object.location.copy()
    pattern.mesh_object.location.x += .01
    bpy.context.view_layer.update()
    try:
        m.resume_cache(scene)
    except ValueError as exc:
        assert "motion or wind" in str(exc), str(exc)
    else:
        raise AssertionError("Changed motion accepted")
    assert scene.frame_current == 5 and not m.running
    np.testing.assert_array_equal(read(), baseline[5])
    pattern.mesh_object.location = original
    bpy.context.view_layer.update()
    # A live continuation can also run past the original endpoint.
    scene.frame_set(15)
    m.resume_cache(scene)
    assert m.running
    scene.frame_set(16)
    opt.simulation_with_animation = False
    assert store.restart_frame(16) == 16
    assert not store.index[40].stale
    api.patterns.set_granularity("Moving", 6.)
    api.data.mesh.rebuild()
    opt.play_frame_cache = True
    assert not opt.play_frame_cache and "topology" in m.cache_notice
    assert len(store.index) == 22
    print("EDIT GUARDS PASS", flush=True)
    m.clear_animation_cache(after=10)
    assert max(store.index) == 10
    m.clear_animation_cache()
    assert not store.index
    m.release_tracks()
    print("ANIMATION CACHE PASS", flush=True)


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    Qianyi.register()
    with tempfile.TemporaryDirectory() as temp:
        try:
            run(Path(temp))
        finally:
            m.release_tracks()
