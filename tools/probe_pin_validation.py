"""Exercise first-install verification, invalidation and exact RNA fallback in Blender."""

from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Qianyi
from Qianyi.model import _pin_indices as pins, _pin_validation as val


def check_schema():
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "empty.blend"
        bpy.data.libraries.write(str(file), set(), compress=False)
        raw = file.read_bytes()
    tables = val._schema(raw)
    assert val._matches(tables)
    for name, field in (("Mesh", "totvert"), ("Mesh", "vdata"), ("Mesh", "vertex_group_names"),
                        ("CustomData", "typemap[53]"), ("CustomDataLayer", "*data"),
                        ("MDeformVert", "totweight"), ("MDeformWeight", "weight")):
        size, original = tables[name]
        kind, offset, length = original[field]
        for bad in (("void*", offset, length), (kind, offset + 4, length), (kind, offset, length + 4)):
            mutated = dict(tables)
            mutated[name] = size, {**original, field: bad}
            assert not val._matches(mutated)
    for bad in (raw[:40], raw + b"SDNANAME", raw.replace(b"SDNANAME", b"SDNANAMX")):
        try:
            val._schema(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid SDNA accepted")
    with patch.object(val, "_schema", return_value=mutated), patch.object(pins, "_reader") as reader:
        assert not val._check_layout(bpy.data)
        reader.assert_not_called()
    print("PASS: SDNA fields, missing data and rejected layouts before memory access")


def check_install(folder):
    receipt = folder / "test.txt"
    with patch.object(val, "_key", return_value=(receipt, "build-A")):
        with patch.object(val, "_probe", wraps=val._probe) as probe:
            assert val.initialize()
            assert val.initialize()
            assert probe.call_count == 1
            before = receipt.read_bytes()
            assert b"pass" in before
            with patch.object(val, "_key", return_value=(receipt, "build-B")):
                assert not val.initialize() and pins._snapshot is None
            for bad in (b"", before[:5], before + b"extra", b"build-A 432 480"):
                receipt.write_bytes(bad)
                assert not val.initialize() and pins._snapshot is None
            assert probe.call_count == 1
            for i in (2, 3):
                assert bpy.ops.qmyi.verify_vertex_groups() == {'FINISHED'}
                assert pins._snapshot and probe.call_count == i
        with patch.object(val.subprocess, "run", return_value=val.subprocess.CompletedProcess([], 1, b"")) as live:
            assert not val.initialize(manual=True) and pins._snapshot is None
            assert not val.initialize() and live.call_count == 1
        for output in (b"", b"QIAN_YI_PIN_OK wrong-build"):
            with patch.object(val.subprocess, "run", return_value=val.subprocess.CompletedProcess([], 0, output)):
                assert not val.initialize(manual=True) and pins._snapshot is None
        with patch.object(val, "_probe", side_effect=OSError("probe interrupted")):
            assert not val.initialize(manual=True)
        assert receipt.read_bytes() == b"build-A fail"
        with patch.object(val, "_save", side_effect=PermissionError("read only")):
            assert not val.initialize(manual=True) and pins._snapshot is None
        assert val.initialize(manual=True)
    print("PASS: first activation, cached pass/fail, changed build, corrupt receipt, retry and storage error")


def check_weights():
    mesh = bpy.data.meshes.new("Probe")
    obj = bpy.data.objects.new("Probe", mesh)
    try:
        n = 8193
        obj.data.from_pydata([(i, i % 2, 0) for i in range(n)], [], [(0, 1, 2)])
        props = obj.qmyi_simulation_props
        keys = (props.fix_pin_group_name, props.attach_pin_group_name)
        extra, a, b = (obj.vertex_groups.new(name=k) for k in ("Other", *keys))
        rng = np.random.default_rng(162)
        snapshot = pins._snapshot
        assert snapshot is not None

        def compare(reader, fast):
            with patch.object(pins, "_snapshot", None):
                ref = props.vertex_group_weights(*keys)
            with patch.object(pins, "_snapshot", reader):
                assert (pins.occupied_vertices(obj) is not None) == fast
                got = props.vertex_group_weights(*keys)
            for key in keys:
                np.testing.assert_array_equal(got[key], ref[key])

        compare(snapshot, True)
        for group in (a, extra, b):
            for value in (0., .125, .73, 1.):
                group.add(rng.choice(n, 42, replace=False).tolist(), value, 'REPLACE')
        a.add([0, n // 2, n - 1], 1., 'REPLACE')
        b.add([n - 1], .375, 'REPLACE')
        compare(snapshot, True)
        for slot in (1, 2, 3):
            def invalid(address, size):
                invalid.calls += 1
                buf = snapshot(address, size)
                if (invalid.calls - 1) % slot == slot - 1:
                    buf[:] = 255
                return buf
            invalid.calls = 0
            compare(invalid, False)
        a.remove([n // 2])
        obj.vertex_groups.remove(extra)
        compare(snapshot, True)
        obj.vertex_groups.remove(a)
        compare(snapshot, True)
        b.add(list(range(n)), 0.5, 'REPLACE')
        compare(snapshot, False)
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
    print("PASS: exact weights after randomized painting, overlaps, removal, reindexing and failed snapshots")


def main():
    with tempfile.TemporaryDirectory() as folder:
        original = (bpy.data.is_dirty, bpy.data.filepath, tuple(bpy.data.meshes), tuple(bpy.data.objects))
        with patch.object(val, "_key", return_value=(Path(folder) / "initial.txt", "test")):
            Qianyi.register()
            check_schema()
            if pins.supported_host():
                check_install(Path(folder))
                check_weights()
            with patch.object(pins, "supported_host", return_value=False):
                assert not val.initialize() and pins._snapshot is None
        assert original == (bpy.data.is_dirty, bpy.data.filepath, tuple(bpy.data.meshes), tuple(bpy.data.objects))
    print("PASS: current file and data untouched")


if __name__ == "__main__":
    main()
