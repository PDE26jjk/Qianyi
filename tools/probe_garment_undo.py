"""Run in a separate factory-startup Blender window. No user file is opened."""
import sys
import json
import re
import time
import traceback
from pathlib import Path
import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import Qianyi
Qianyi.register()
from Qianyi import qyapi as api


def exercise():
    api.projects.create("Baseline")
    api.patterns.create([[0,0],[40,0],[40,40],[0,40]], name="panel")
    ref = api.refs.describe("panel")["pattern"]
    bpy.ops.ed.undo_push(message="baseline")
    yield .3
    example = (root/"docs"/"garment-v1.md").read_text(encoding="utf8")
    doc = json.loads(re.findall(r"```json\n(.*?)```",example,re.S)[1])
    for i in range(1,10):  # Extra instance pairs for a batch build.
        doc["patterns"].extend(dict(p,id=p["id"]+str(i)) for p in doc["patterns"][:2])
        seam = json.loads(json.dumps(doc["sewings"][0]))
        seam["id"] += str(i)
        seam["a"]["pattern"] += str(i)
        seam["b"]["pattern"] += str(i)
        doc["sewings"].append(seam)
    start = time.perf_counter()
    result = api.garments.import_spec(doc,name="Staged")
    print("@@ build", time.perf_counter()-start,result["accepted"], flush=True)
    newref = result["id_map"]["patterns"]["outer"]
    assert api.refs.resolve(newref)["name"] == "outer"
    yield .4
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
        assert bpy.ops.ed.undo() == {"FINISHED"}
    yield .4
    assert api.refs.resolve(ref)["name"]=="panel"
    assert len(api.state()["projects"])==1
    try:
        api.refs.resolve(newref)
    except api.QyapiError:
        pass
    else:
        raise AssertionError("Undone panel still resolves")
    print("@@ one undo restored baseline",flush=True)


steps = exercise()
def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick,first_interval=1.)
