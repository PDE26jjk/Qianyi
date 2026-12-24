"""Blender --factory-startup --python tools/probe_library_undo.py in a disposable UI process."""
from pathlib import Path
import os
import sys
import tempfile
import traceback

import bpy

if os.environ.get("QY_GC_UI_LOG"):
    sys.stdout = sys.stderr = open(os.environ["QY_GC_UI_LOG"], "w", buffering=1)

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])
import Qianyi
from Qianyi import qyapi as api
from Qianyi.ui.panels import gc_cache, library

assert not bpy.app.background and not bpy.data.filepath
Qianyi.register()


def check_draw(tree):
    from types import SimpleNamespace
    from unittest.mock import patch
    from Qianyi import project_library
    from Qianyi.model.pattern import Pattern

    class Layout:
        def __getattr__(self, _):
            return lambda *args, **kwargs: self

    panel = SimpleNamespace(layout=Layout())
    for name in ("_draw_filters", "_draw_details", "_draw_generators"):  # Panel helper methods.
        setattr(panel, name, getattr(library.QY_PT_gc_library, name).__get__(panel))
    with patch.object(project_library, "load", side_effect=AssertionError("Unexpected Python")), \
            patch.object(Pattern, "generate_mesh", side_effect=AssertionError("Unexpected mesh")):
        for width in (166, 540):  # Exercise both gallery layout branches.
            context = SimpleNamespace(space_data=SimpleNamespace(node_tree=tree),
                                      region=SimpleNamespace(width=width), preferences=bpy.context.preferences)
            library.QY_PT_gc_library.draw(panel, context)
            library.QY_PT_gc_generator_property.draw(panel, context)


def exercise():
    c = api.components
    api.projects.create("Test")
    tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
    area = max(bpy.context.window_manager.windows[0].screen.areas, key=lambda a: a.width*a.height)
    area.type = "NODE_EDITOR"
    area.ui_type = tree.bl_idname
    area.spaces.active.node_tree = tree
    area.spaces.active.show_region_ui = True
    yield .25
    assert library.columns(170) == 1 and library.columns(540) == 5
    (root/"build"/"gc-tests").mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=root/"build"/"gc-tests") as d:
        print("Temporary UI test library", d, c.libraries(), flush=True)
        rec = c.create_library(d, "Wardrobe")
        c.bind(d)
        c.trust(d)
        row = c.scaffold(rec["id"], "skirt", template="knife_pleats")
        key = row["component"]
        tree.library_component_id = key
        tree.library_scope = rec["id"]
        entry = gc_cache.refresh(tree, render=True)[0]
        assert gc_cache.icon(gc_cache.key(tree, entry)), entry
        for n in (16, 24):  # Different parameters on the same component.
            api.generators.create(key, {"count": n}, name=f"Skirt{n}")
        bpy.context.scene.qmyi.auto_rebuild_mesh = True
        broken = c.scaffold(rec["id"], "broken")
        Path(broken["file"]).write_text('raise ValueError("broken thumbnail")')
        rows = gc_cache.refresh(tree, render=True)
        assert "error" in rows[1] and gc_cache.icon(gc_cache.key(tree, rows[0]))
        check_draw(tree)
        src = Path(row["file"])
        marker = Path(d)/"executed"
        src.write_text(src.read_text().replace("2.5 if", "2.2 if") +
                       f"\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\n")
        before = [g["revision"] for g in api.generators.list()["generators"]]
        plan = c.preview_update(key)
        assert marker.exists()
        bpy.ops.ed.undo_push(message="GC baseline")
        yield .4
        window = bpy.context.window_manager.windows[0]
        with bpy.context.temp_override(window=window, area=area):
            assert bpy.ops.qmyi.project_component("EXEC_DEFAULT", True, action="apply", key=key,
                                                  token=plan["token"]) == {"FINISHED"}
        marker.unlink()
        after = [plan["revision"]]*2
        yield .4
        assert [g["revision"] for g in api.generators.list()["generators"]] == after
        for op, expected in ((bpy.ops.ed.undo, before), (bpy.ops.ed.redo, after)):  # Explicit history actions.
            print("History", op, flush=True)
            with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
                assert op() == {"FINISHED"}
            yield .45
            rows = api.generators.list()["generators"]
            assert [g["revision"] for g in rows] == expected, rows
            assert [g["parameters"]["count"] for g in rows] == [16, 24]
            assert not marker.exists() and "2.2 if" in src.read_text()
            assert c.info(key)["pending"] == (expected == before)
        print("UI UNDO PASS", flush=True)
        src.write_text(src.read_text().replace("h, folds),", "h+50, folds),").replace(
            "(float(u), h)", "(float(u), h+50)"))
        plan = c.preview_update(key)
        c.reload(key, token=plan["token"])
        marker.unlink()
        yield .35
        for op, expected in ((bpy.ops.ed.undo, after), (bpy.ops.ed.redo, [plan["revision"]]*2)):
            with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
                assert op() == {"FINISHED"}
            yield .4
            rows = api.generators.list()["generators"]
            assert [g["revision"] for g in rows] == expected
            assert not marker.exists()
            tree = next(t for t in bpy.data.node_groups if t.bl_idname == "QianyiNodeTree")
            height = max(v.co.y for v in tree.patterns[0].vertices)
            assert height == (600 if expected == after else 650)
        print("API UNDO PASS", flush=True)
        api.generators.create("gc_shirt", name="Shirt")
        yield .3
        for change, count in (({"sleeveless": True}, 2),
                              ({"sleeveless": False, "collar_style": "Turtle"}, 6)):
            api.generators.set_params("Shirt", change)
            yield .35
            assert len(api.generators.get("Shirt")["patterns"]) == count
        print("UI SHIRT PASS", flush=True)


steps = exercise()


def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    gc_cache.clear()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=1.)
