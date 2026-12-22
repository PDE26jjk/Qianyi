"""Run with blender -b --factory-startup --python-exit-code 1 -P tools/probe_pin_groups.py."""

from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import Qianyi
from probe_pattern_uv import build_square


def main():
    Qianyi.register()
    from Qianyi import global_data
    from Qianyi.model.model_data import refresh_all_uuids

    global_data.renderers_enabled = False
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


if __name__ == "__main__":
    main()
