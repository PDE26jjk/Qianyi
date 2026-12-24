"""Run in factory-startup background Blender. Build the catalog and inspect stitch grids only."""
import os
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])

import Qianyi
from Qianyi import qyapi as api
from Qianyi.patternlib import registry, component


def check(tree, key, values):
    spec = component.build_component(key, values)
    assert len(tree.patterns) == len(spec.patterns)
    api.data.mesh.rebuild()
    rows = api.data.sewing.read_many()
    if not values:
        expected = {"gc_shirt": 6, "gc_fitted_shirt": 10, "gc_fitted_bodice": 6,
                    "waistband": 2, "gc_simple_lapel_collar": 1, "gc_pencil_skirt": 8,
                    "gc_pants": 5, "gc_skirt_many_panels": 4}
        if key in expected:
            assert len(rows) == expected[key]
    xy = {p.name: api.data.mesh.read(p.name, ["material_xy"])["material_xy"] for p in tree.patterns}
    assert len(rows) == len(spec.seams) and (rows or len(tree.patterns) == 1)
    assert len(xy) == len(tree.patterns)
    from Qianyi.patternlib.land import land_pattern, landed_boundary
    from Qianyi.patternlib.curves import signed_area
    for panel in spec.patterns:  # Include arc interiors, not only collinear corner chords.
        assert signed_area(landed_boundary(land_pattern(panel))) > 0, panel.name
    for row in rows:  # Every seam is sampled on its actual pair of meshes.
        a, b = row["a"]["name"], row["b"]["name"]
        pairs = row["pairs"]
        assert len(pairs) >= 2, (a, b, row["index"])
        assert len(np.unique(pairs, axis=0)) == len(pairs)
        left, right = xy[a][pairs[:, 0]], xy[b][pairs[:, 1]]
        if a == b:
            assert np.all(pairs[:, 0] != pairs[:, 1])
            # Paired dart legs have a common apex and equal material distance from it.
            seam = tree.sewings[row["index"]]
            first = seam.side1.spans[0].line1
            apex = np.asarray(first.vertex1.co)
            np.testing.assert_allclose(np.linalg.norm(left-apex, axis=1),
                                       np.linalg.norm(right-apex, axis=1), atol=.01)
        if key == "gc_pencil_skirt" and values and a != b:
            assert min(left[:, 1]) > 50. and min(right[:, 1]) > 50.
        if key == "gc_skirt_2" and values:
            assert min(left[:, 1]) > .01 and min(right[:, 1]) > .01
        if key == "gc_asym_circle_skirt":
            np.testing.assert_allclose(left, right, atol=.001)
        if key in {"gc_shirt", "gc_fitted_shirt"} and "half" in a and b in {"collar_front", "collar_back", "hood"}:
            # Both expanded collar ends must reach the shoulder, including the second arc piece.
            torso = next(p for p in tree.patterns if p.name == a)
            shoulder = next(e for e in torso.edges if e.name == "shoulder")
            np.testing.assert_allclose(left[-1], shoulder.vertex0.co, atol=.001)
            np.testing.assert_allclose(left[0], torso.edges[0].vertex1.co, atol=.001)
        if key == "gc_skirt_many_panels":
            np.testing.assert_allclose(left[:, 1], right[:, 1], atol=.001)
        if key in {"gc_shirt", "gc_fitted_shirt"} and b.startswith("sleeve") and not a.startswith("sleeve"):
            assert left[0, 1] > left[-1, 1] and right[0, 1] > right[-1, 1]
    print("OK", key, values, len(xy), len(rows), sum(len(s["pairs"]) for s in rows), flush=True)


def main():
    variants = {
        "gc_circle_skirt": [{"suns": 1.0}, {"suns": 1.5}],
        "gc_asym_circle_skirt": [{"front_length": .5}, {"front_length": 1.}],
        "gc_skirt_many_panels": [{"n_gcd_panels": 7}, {"n_gcd_panels": 4}],
        "gc_shirt": [{"sleeveless": True}, {"sleeveless": False, "collar_style": "Turtle"},
                     {"collar_style": "SimpleLapel"}, {"collar_style": "Hood"},
                     {"collar_style": "NoPanelsCollar"}],
        "gc_fitted_shirt": [{"sleeveless": True}, {"sleeveless": False, "collar_style": "Turtle"}],
        "gc_simple_lapel_collar": [{"standing": True}],
        "gc_pencil_skirt": [{"front_slit": .12, "left_slit": .25, "right_slit": .25}],
        "gc_skirt_2": [{"bottom_cut": .4, "flare": 4.}],
    }
    failures = []
    for key in registry.component_ids():  # Independent projects prevent cross-component sampling.
        api.projects.create("Catalog")
        tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
        try:
            print("BUILD", key, flush=True)
            api.generators.create(key, name="Item")
            check(tree, key, {})
            for values in variants.get(key, ()):  # Exercise changes in owned panel count.
                print("EDIT", key, values, flush=True)
                api.generators.set_params("Item", values)
                check(tree, key, values)
        except Exception as exc:
            failures.append((key, str(exc)))
            traceback.print_exc()
        finally:
            api.projects.remove("Catalog")
    assert not failures, failures
    print("CATALOG PASS", flush=True)


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    Qianyi.register()
    main()
