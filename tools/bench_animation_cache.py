"""Background Blender: benchmark actual engine snapshots and indexed pose I/O."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import json

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
import Qianyi
from Qianyi import qyapi as api
from Qianyi.simulation.simulation_manager import simulation_manager as manager
from Qianyi.simulation.animation_cache import FrameStore


def measure(folder, spacing, frames=120, interval=30):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    api.projects.create("Sheet")
    api.patterns.create([[0, 0], [800, 0], [800, 600], [0, 600]], name="Test", granularity_mm=spacing)
    obj = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree").patterns[0].mesh_object
    xyz = np.empty((len(obj.data.vertices), 3), "f")
    obj.data.vertices.foreach_get("co", xyz.ravel())
    pins = obj.vertex_groups.get("QYPinFix") or obj.vertex_groups.new(name="QYPinFix")
    pins.add(np.flatnonzero(xyz[:, 1] >= xyz[:, 1].max()-.0001).tolist(), 1., 'REPLACE')
    api.sim.prepare(solver="PDNewton", parameters=dict(ground=False, pd_iters=2), step_h=.004)
    engine = manager.simulator
    for _ in range(4):  # Warm up kernels before timing cache work.
        engine.update(.004)
    ram, disk = FrameStore(), FrameStore(folder/f"test-{spacing}.sqlite3")
    def time_call(fn):
        start = perf_counter()
        value = fn()
        return (perf_counter()-start)*1000, value
    plain, snapshots, native = [], [], []
    try:
        for frame in range(frames):  # Each sample advances one fresh substep.
            engine.update(.004)
            vertices = engine.get_simulation_data()
            snapshot = b""
            if frame % interval == 0:
                ms, snapshot = time_call(engine.animation_checkpoint)
                native.append(ms)
            def save(store):
                store.write(frame, 'a'*32, 'sheet', 'b'*40, 'd'*40, vertices, snapshot)
            times = [time_call(lambda: save(store))[0] for store in (ram, disk)]
            (snapshots if snapshot else plain).append(times)
        stop_capture, tail = time_call(engine.animation_checkpoint)
        stop_write, _ = time_call(lambda: disk.seal(frames-1, tail))
        volume = disk.path.stat().st_size
        state_bytes = sum(s.state_bytes for s in disk.index.values())
        disk.close()
        open_ms, disk = time_call(lambda: FrameStore(disk.path))
        reads = []
        for frame in np.random.default_rng(7).permutation(frames).tolist():  # Timed random reads.
            ms, data = time_call(lambda: disk.read(frame))
            reads.append(ms)
            np.testing.assert_array_equal(data[3], ram.read(frame)[3])
        def stats(times):
            return np.percentile(times, [50, 95], axis=0).round(4).tolist()
        print("CACHE_BENCH", json.dumps(dict(vertices=len(xyz), frames=frames, interval=interval,
              pose_bytes=vertices.nbytes, disk_bytes=volume, state_bytes=state_bytes,
              checkpoint_capture_ms=stats(native), ram_disk_ms=stats(plain),
              checkpoint_ram_disk_ms=stats(snapshots), read_ms=stats(reads), open_ms=open_ms,
              stop_ms=stop_capture+stop_write, mean_disk_with_capture_ms=(sum(native)+sum(t[1] for t in plain+snapshots))/frames)), flush=True)
    finally:
        ram.close()
        disk.close()
        api.sim._discard_payload()


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    Qianyi.register()
    with TemporaryDirectory() as scratch:
        for mm in (10., 3.5, 2.):
            measure(Path(scratch), mm)
