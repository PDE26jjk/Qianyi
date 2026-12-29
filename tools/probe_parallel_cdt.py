"""Headless mesh rebuild regression. Set QYDP_PYD_DIR to a current or legacy build."""
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_probe_scene as fixture

sys.path.insert(0, fixture.QYIDP_BUILD)
fixture.import_addon(fixture.ADDON_PATH, "qmyi")
fixture.register_core()
import Qianyi_DP
from qmyi.model.pattern_mesh import triangulator_choice

project = fixture.build_fixture()
settings = bpy.context.scene.qmyi
settings.triangulator = "3"
modern = hasattr(Qianyi_DP.geometry, "cpu_cdt_threshold")
assert triangulator_choice() == (3 if modern else 1)
old = None
for workers in (1, 4, 2, 4):
    settings.mesh_workers = workers
    project.rebuild_pending_meshes(force_all=True)
    current = []
    for p in project.patterns:
        assert not p.is_invalid and not p.mesh_pending, p.mesh_error
        faces = np.sort(p.mesh_triangles, axis=1)
        current.append(faces[np.lexsort(faces.T)])
    if old is not None:
        for a, b in zip(old, current):
            np.testing.assert_array_equal(a, b)
    old = current
print("PASS mesh workers, modern engine:", modern, flush=True)
