"""Blender -b --factory-startup -P tools/bench_animation_resume.py -- --scene <file.blend>."""
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
import Qianyi
from Qianyi.simulation.simulation_manager import simulation_manager as m


def snapshot():
    blob = m.simulator.animation_checkpoint()
    version, n, nc = struct.unpack_from("<iii", blob)
    assert version == 0x51414331
    xyz = m.simulator.get_simulation_data(True).reshape(-1, 3).copy()
    vel = np.frombuffer(blob, "<f4", count=nc*3, offset=76+24*n).reshape(-1, 3).copy()
    assert np.isfinite(xyz).all() and np.isfinite(vel).all()
    return xyz, vel, m.simulator.check_intersections()["crossings"]


def play(path, first, last, *, record=False, resume=False):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    scene = bpy.context.scene
    scene.frame_set(first)
    ctl = scene.qmyi.simulation
    ctl.disk_frame_cache = record
    ctl.checkpoint_interval = 3
    ctl.record_frame_cache = record
    start = time.perf_counter()
    if resume:
        m.resume_cache(scene)
    else:
        ctl.simulation_with_animation = True
    assert m.running, m.contact_error
    print("RUN", first, last, record, resume, "start_ms", (time.perf_counter()-start)*1000,
          m.cache_notice, flush=True)
    result = [snapshot()]
    for f in range(first+1, last+1):  # Blender must evaluate the animation in frame order.
        scene.frame_set(f)
        assert m.running, m.contact_error
        result.append(snapshot())
    ctl.simulation_with_animation = False
    return result


def compare(reference, other):
    for i, name in enumerate(("position_mm", "velocity_mm_s")):
        a, b = (np.stack([item[i] for item in data]) for data in (reference, other))
        errors = np.linalg.norm(a-b, axis=2)*1000
        print(name, json.dumps(dict(peak=errors.max(axis=1).tolist(),
              rms=np.sqrt((errors**2).mean(axis=1)).tolist(), p95=np.percentile(errors, 95, axis=1).tolist())))
    print("crossings", [r[2] for r in reference], [r[2] for r in other], flush=True)


def test(path):
    print("START", path.name, flush=True)
    # Keep the saved pose when opening a release example in a development build.
    # The sampler includes the extension version in its key. A version change can
    # trigger a one-time resample even when the ordered rest mesh is identical.
    from Qianyi.simulation.animation_tracks import cloth_layout
    from Qianyi.simulation.simulation_manager import participation_objects
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    def panels():
        return [o for o in participation_objects() if o.qmyi_simulation_props.is_pattern_mesh]
    layout = cloth_layout(panels())
    saved = [o.qmyi_simulation_props.get_simulation_vertices() for o in panels()]
    m.setup_data()
    assert layout == cloth_layout(panels())
    for obj, pose in zip(panels(), saved):  # Restore the source pose on the verified mesh.
        obj.qmyi_simulation_props.set_simulation_vertices(pose)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False)
    reference = play(path, 1, 7, record=True)
    second = play(path, 1, 7)
    print("REPEAT", flush=True)
    compare(reference, second)
    begin = reference[:4]
    rest = play(path, 4, 7, record=True, resume=True)
    store = m.track(bpy.context.scene)
    assert store.restart_frame(4) == 4
    print("SIZE", store.path.stat().st_size, store.size, flush=True)
    print("BOUNDARY", flush=True)
    compare(begin[-1:], rest[:1])
    np.testing.assert_array_equal(begin[-1][0], rest[0][0])
    np.testing.assert_array_equal(begin[-1][1], rest[0][1])
    print("RESTART", flush=True)
    compare(reference, begin[:3]+rest)
    # The resumed segment saves frame 5 as a checkpoint. Exercise catch-up at 6.
    assert store.restart_frame(6) == 5
    middle = play(path, 6, 7, record=True, resume=True)
    print("CATCHUP", flush=True)
    compare(rest[-2:], middle)
    print("PASS", path.name, flush=True)


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", required=True, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    Qianyi.register()
    with tempfile.TemporaryDirectory() as root:
        try:
            test(Path(shutil.copyfile(args.scene, Path(root)/args.scene.name)))
        finally:
            m.release_tracks()
