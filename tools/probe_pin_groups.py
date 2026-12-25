"""Run with blender -b --factory-startup --python-exit-code 1 -P tools/probe_pin_groups.py.

Append -- --bench-rebuild to compare normal and RNA-only 1 mm rebuilds.
Use the same Blender build, backend, and machine for before/after comparisons.
"""

from pathlib import Path
import sys
from unittest.mock import patch

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import Qianyi
from probe_pattern_uv import build_square


def check_sparse_reads():
    from Qianyi.model import _pin_indices as pins

    mesh = bpy.data.meshes.new("SparsePins")
    n = 2049
    mesh.from_pydata([(i, i % 2, 0) for i in range(n)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new("SparsePins", mesh)
    try:
        props = obj.qmyi_simulation_props
        keys = (props.fix_pin_group_name, props.attach_pin_group_name)
        fixed, attached = (obj.vertex_groups.new(name=k) for k in keys)
        assert not any(np.any(a) for a in props.vertex_group_weights(*keys).values())
        fixed.add([0, 42, n - 1], 0.25, 'REPLACE')
        attached.add([42, 567], 0.5, 'REPLACE')
        if pins._snapshot is not None:
            assert pins.occupied_vertices(obj) == [0, 42, 567, n - 1]
        with patch.object(pins, "_snapshot", None):
            reference = props.vertex_group_weights(*keys)
        for reader in (pins._snapshot, lambda address, size: np.zeros(size, dtype=np.uint8)):
            with patch.object(pins, "_snapshot", reader):
                result = props.vertex_group_weights(*keys)
                for k in keys:
                    np.testing.assert_array_equal(result[k], reference[k])
        with patch.object(pins, "_snapshot", side_effect=OSError("partial read")):
            np.testing.assert_array_equal(props.get_vertex_group_weight(keys[0]), reference[keys[0]])
        fixed.remove([0, 42, n - 1])
        fixed.add([99], 0.75, 'REPLACE')
        assert np.flatnonzero(props.get_vertex_group_weight(keys[0])).tolist() == [99]
        attached.add(list(range(n)), 0.5, 'REPLACE')
        assert pins.occupied_vertices(obj) is None
        assert np.all(props.get_vertex_group_weight(keys[1]) == 0.5)
        print("PASS: sparse snapshot, failed reads, same-size edits and dense fallback")
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def check_triangle_writes():
    from Qianyi.model import pattern_mesh as pm

    xy = np.array([(0, 0), (2, 0), (2, 3), (0, 3)], dtype=np.float32)
    triangles = np.array([[0, 1, 2], [0, 2, 3]], dtype="l")
    for count in (1, 2):
        for allowed in (False, pm.verified_mesh_layout()):
            mesh = bpy.data.meshes.new("TriangleProbe")
            try:
                with patch.object(pm, "verified_mesh_layout", return_value=allowed):
                    indices = pm._write_triangles(mesh, xy, triangles[:count])
                assert memoryview(indices).format == "i"
                mesh.update(calc_edges=True)
                np.testing.assert_array_equal([v.co[:] for v in mesh.vertices],
                                              np.column_stack((xy, np.zeros(len(xy)))))
                np.testing.assert_array_equal([f.vertices[:] for f in mesh.polygons],
                                              triangles[:count])
                assert [f.loop_start for f in mesh.polygons] == list(range(0, 3 * count, 3))
                assert all(f.loop_total == 3 for f in mesh.polygons)
            finally:
                bpy.data.meshes.remove(mesh)
    print("PASS: triangle positions, offsets, final face and C int corner buffer")


def benchmark_rebuild(tree):
    from statistics import median
    from time import perf_counter
    from Qianyi.model import _pin_indices as pins, pattern_mesh as pm

    bpy.context.scene.qmyi.triangulator = '1'
    print("Rebuild benchmark:", bpy.app.build_hash, "verified:", pm.verified_mesh_layout())
    for fraction in (0.0, 0.001, 0.5):
        pattern = build_square(tree, "Bench", 400.0, granularity=1.0)
        obj = pattern.mesh_object
        n = len(obj.data.vertices)
        key = obj.qmyi_simulation_props.fix_pin_group_name
        if fraction:
            obj.vertex_groups[key].add(list(range(int(n * fraction))), 0.75, 'REPLACE')
        samples = {"normal": [], "rna": []}
        for cycle in range(7):
            for mode in ("normal", "rna", "rna", "normal"):
                fast = mode == "normal"
                with patch.object(pins, "_snapshot", pins._snapshot if fast else None), \
                        patch.object(pm, "verified_mesh_layout",
                                     pm.verified_mesh_layout if fast else lambda: False):
                    start = perf_counter()
                    pattern.generate_mesh(force=True)
                    elapsed = (perf_counter() - start) * 1000
                assert not pattern.is_invalid, pattern.mesh_error
                if cycle:
                    samples[mode].append(elapsed)
        print(f"1 mm gCDT, {n} vertices, {len(obj.data.polygons)} faces, "
              f"painted {fraction:.1%}, median ms:",
              {k: round(median(v), 2) for k, v in samples.items()}, flush=True)


def main():
    Qianyi.register()
    from Qianyi import global_data
    from Qianyi.model.model_data import refresh_all_uuids

    global_data.renderers_enabled = False
    check_sparse_reads()
    check_triangle_writes()
    tree = bpy.data.node_groups.new("PinProbe", "QianyiNodeTree")
    tree.get_default_fabric()
    refresh_all_uuids()
    pattern = build_square(tree, "painted", 140.0, granularity=10.0)
    obj = pattern.mesh_object
    props = obj.qmyi_simulation_props
    fixed, attached = props.fix_pin_group_name, props.attach_pin_group_name
    n = len(obj.data.vertices)
    assert n > 20
    empty = props.vertex_group_weights(fixed, attached)
    assert not any(np.any(a) for a in empty.values())

    # Keep the original wrapper alive while painting through Blender itself.
    obj.vertex_groups.new(name="Other").add([0, 3], 0.9, 'REPLACE')
    obj.vertex_groups[fixed].add([0, 1], 0.25, 'REPLACE')
    obj.vertex_groups[attached].add([1, 2], 0.75, 'REPLACE')
    a = np.zeros(n, np.float32)
    b = np.zeros_like(a)
    a[:2] = 0.25
    b[1:3] = 0.75
    np.testing.assert_array_equal(props.get_vertex_group_weight(fixed), a)
    np.testing.assert_array_equal(props.get_vertex_group_weight(attached), b)
    obj.vertex_groups[fixed].remove([0])
    a[0] = 0
    got = obj.qmyi_simulation_props.vertex_group_weights(fixed, attached)
    np.testing.assert_array_equal(got[fixed], a)
    np.testing.assert_array_equal(got[attached], b)
    got[attached][:] = 0
    np.testing.assert_array_equal(props.get_vertex_group_weight(attached), b)

    pattern.generate_mesh(force=True)
    assert not pattern.is_invalid
    after = obj.qmyi_simulation_props.vertex_group_weights(fixed, attached)
    np.testing.assert_array_equal(after[fixed], a)
    np.testing.assert_array_equal(after[attached], b)
    obj.vertex_groups.remove(obj.vertex_groups[fixed])
    assert not props.get_vertex_group_weight(fixed).any()
    np.testing.assert_array_equal(props.get_vertex_group_weight(attached), b)
    pattern.granularity = 7.0
    pattern.generate_mesh(force=True)
    assert not pattern.is_invalid and len(obj.data.vertices) != n
    after = obj.qmyi_simulation_props.vertex_group_weights(fixed, attached)
    assert not after[fixed].any()
    assert after[attached].max() == 0.75
    print("PASS: empty, overlapping, painted, removed and remapped pin groups")
    if "--bench-rebuild" in sys.argv:
        benchmark_rebuild(tree)


if __name__ == "__main__":
    main()
