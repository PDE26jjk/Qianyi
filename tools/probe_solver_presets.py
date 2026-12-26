"""Blender -b --factory-startup --python-exit-code 1 -P tools/probe_solver_presets.py."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile

import bpy


def register():
    spec = importlib.util.spec_from_file_location(
        "qmyi", Path(__file__).resolve().parents[1] / "Qianyi" / "__init__.py")
    addon = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = addon
    spec.loader.exec_module(addon)
    addon.register()


def panel():
    return bpy.context.scene.qmyi.solver


def state():
    p = panel()
    return (lib.capture(p), p.wind_object, lib.current(p), p.previous_preset.payload,
            p.previous_preset.name, p.previous_preset.wind)


def rejected(action, *args):
    before = state()
    try:
        action(*args)
    except (ValueError, RuntimeError, TypeError):
        assert state() == before
        return
    raise AssertionError(f"Unexpected success: {action}")


def roundtrip(path):
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    return panel()


def legacy(folder):
    p = panel()
    assert lib.current(p) == "Default"
    p.pd_iters = 7
    p.linear_iters = 13
    p.step_h = .001
    p.apply_on_start = False
    p.add_custom("warm_start", 1)
    p.add_custom("user_example", 12.5)
    old = lib.capture(p)
    p = roundtrip(folder / "legacy.blend")
    assert lib.capture(p) == old and not len(p.saved_presets)
    assert lib.current(p) == "Custom"
    assert bpy.ops.qmyi.solver_save_preset(preset="雪衣") == {'FINISHED'}
    assert lib.current(p) == "雪衣"
    rejected(lib.save, p, "雪衣")
    rejected(lib.save, p, "default")
    assert bpy.ops.qmyi.solver_fitting() == {'FINISHED'}
    assert (p.pd_iters, p.linear_iters) == (2, 6) and abs(p.step_h - .0045) < 1.e-7
    assert p.as_dict()["user_example"] == 12.5 and not p.apply_on_start
    assert lib.current(p) == "Fast Fitting"
    p = roundtrip(folder / "switched.blend")
    assert lib.current(p) == "Fast Fitting"
    assert bpy.ops.qmyi.solver_restore() == {'FINISHED'}
    assert lib.capture(p) == old and lib.current(p) == "雪衣"
    assert p.as_dict()["warm_start"] == 1 and not p.is_property_set("warm_start")
    lib.restore(p)
    assert lib.current(p) == "Fast Fitting"
    lib.select(p, "Accurate")
    assert p.pd_iters == 7 and p.linear_iters == 13
    lib.select(p, "Polar")
    assert p.planar_dat and p.pick_spring and p.velocity_damping == 17
    assert p.apply_on_start
    lib.select(p, "雪衣")
    assert old == lib.capture(p)
    p.gravity = -2.
    assert lib.current(p) == "Custom"
    lib.save(p, "雪衣", replace=True)
    lib.select(p, "Fast Fitting")
    previous = state()
    lib.select(p, "Fast Fitting")
    assert state() == previous
    lib.save(p, "雪衣", replace=True)
    lib.restore(p)
    assert lib.current(p) == "Custom" and p.gravity == -2.
    lib.save(p, "雪衣", replace=True)
    assert len(p.saved_presets) == 1
    assert bpy.ops.qmyi.solver_load_defaults() == {'FINISHED'}
    assert p.apply_on_start and lib.current(p) == "Default"
    lib.restore(p)
    assert lib.current(p) == "雪衣" and p.gravity == -2.
    lib.remove(p, "雪衣")
    assert lib.current(p) == "Custom" and not p.saved_presets
    print("Legacy, switching and recovery passed")


def transfer(folder):
    p = panel()
    f = folder / "transfer.json"
    p.solver_name = "XPBD"
    p.gravity = -3.
    source = lib.capture(p)
    assert bpy.ops.qmyi.solver_export_json(filepath=str(f)) == {'FINISHED'}
    original = bpy.context.scene
    bpy.context.window.scene = bpy.data.scenes.new("Destination")
    p = panel()
    before = lib.capture(p)
    assert bpy.ops.qmyi.solver_import_json(filepath=str(f)) == {'FINISHED'}
    assert lib.capture(p) == source and lib.current(p) == "Imported"
    lib.restore(p)
    assert lib.capture(p) == before
    doc = json.loads(f.read_text(encoding="utf8"))
    doc["settings"]["parameters"]["step_h"] = .002
    f.write_text(json.dumps(doc))
    lib.import_file(p, f)
    assert abs(p.step_h - .002) < 1.e-7
    lib.restore(p)
    assert lib.capture(p) == before
    doc["settings"]["parameters"]["step_h"] = -1
    for bad in ('{}', '{"gravity":2,"gravity":0}', '{"step_h":NaN}', '[]',
                '{"format":"qianyi.solver/99"}', json.dumps(doc)):
        # Each JSON document exercises an independent file import.
        f.write_text(bad)
        rejected(lib.import_file, p, str(f))
    doc["settings"]["parameters"]["step_h"] = .001
    doc["settings"]["custom"].append(["gravity", 3])
    f.write_text(json.dumps(doc))
    rejected(lib.import_file, p, f)
    f.write_text('{"gravity":-1,"new_option":6}')
    lib.import_file(p, f)
    assert p.gravity == -1 and p.as_dict()["new_option"] == 6
    lib.restore(p)
    assert lib.capture(p) == before
    bpy.context.window.scene = original
    assert lib.capture(panel()) == source
    print("Portable, partial and invalid imports passed")


def wind(folder):
    p = panel()
    p.solver_name = "PDNewton"
    bpy.ops.object.effector_add(type='WIND')
    obj = bpy.context.object
    obj.name = "Studio Wind"
    p.wind_mode, p.wind_object, p.wind_scale = "BLENDER", obj, .2
    lib.save(p, "Wind")
    f = folder / "wind.json"
    lib.export_file(p, f)
    obj.name = "Renamed"
    lib.select(p, "Default")
    rejected(lib.import_file, p, f)
    lib.select(p, "Wind")
    assert p.wind_object == obj and p.wind_mode == "BLENDER"
    p = roundtrip(folder / "wind.blend")
    lib.restore(p)
    assert p.wind_mode == "OFF"
    lib.restore(p)
    assert p.wind_object.name == "Renamed"
    p.wind_object.name = "Studio Wind"
    lib.select(p, "Default")
    lib.import_file(p, f)
    assert p.wind_object.name == "Studio Wind"
    print("Wind binding and rename passed")


def session_checks():
    sim = api.sim
    bpy.context.window.scene = bpy.data.scenes.new("Session")
    p = panel()
    api.projects.create("Presets")
    api.patterns.create([[0, 0], [100, 0], [100, 50], [0, 50]], name="panel")
    api.data.mesh.rebuild()
    sim.prepare()
    lib.select(p, "Accurate")
    assert not sim.status()["engine_bound"]
    run = sim.prepare()
    api.data.simulation.advance(run["run_id"], substeps=1, defer=True)
    rejected(lib.select, p, "Default")
    sim._discard_payload()
    controls = bpy.context.scene.qmyi.simulation
    controls.enable_free_simulation = True
    try:
        assert sim.status()["live_running"]
        rejected(lib.select, p, "Fast Fitting")
    finally:
        controls.enable_free_simulation = False
    print("Session protection passed")


if __name__ == "__main__":
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Run in an empty background process")
    register()
    from qmyi import qyapi as api
    from qmyi.model import solver_presets as lib
    with tempfile.TemporaryDirectory() as tmp:
        legacy(Path(tmp))
        transfer(Path(tmp))
        wind(Path(tmp))
        session_checks()
    print("Solver preset checks passed")
