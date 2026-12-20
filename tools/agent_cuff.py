"""Public-only fitted cuff example. Run in a fresh background Blender with -- --out NEW_DIR."""
import argparse
import importlib
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def client():
    key = next((k for k in bpy.context.preferences.addons.keys() if k.split(".")[-1]=="Qianyi"),None)
    if key is None:
        # Source-checkout bootstrap for a factory-startup verification session.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        import Qianyi
        Qianyi.register()
        key = Qianyi.__name__
    return importlib.import_module(key+".qyapi")


def draft():
    outline = {"id":"outline", "vertices":[[0,0],[200,0],[200,160],[0,160]],
               "edges":[{"id":label,"label":label,"ends":[i,(i+1)%4]}
                        for i,label in enumerate(("hem","right","top","left"))]}
    outline["edges"][2].update(kind="spline", points=[[100,168]])
    quilt = {"id":"quilt","vertices":[[20,80],[180,80]],
             "edges":[{"id":"bar","ends":[0,1]}]}
    panels = [dict(id=name, sketch="cuff", fabric="shell",mirror=name.endswith("B"),
                   granularity_mm=10, collision_layer=0,
                   anchor_mm=[230*(i%2),200*(i//2)]) for i,name in enumerate(("OF","OB","IF","IB"))]
    seams = []
    for layer in ("O","I"):  # Pair the two half-cylinder edges in each layer.
        for edge in ("left","right"):
            def side(suffix, breaks):
                key=edge if suffix=="F" else ("left" if edge=="right" else "right")
                if suffix=="B":
                    breaks=breaks[::-1]
                return dict(pattern=layer+suffix, spans=[
                    dict(path="outline",start=[key,a],end=[key,b],reverse=suffix=="B")
                    for a,b in zip(breaks,breaks[1:])])
            seams.append(dict(id=layer+edge,a=side("F",[0,.45,1]), b=side("B",[0,.3,.65,1])))
    for half in ("F","B"):  # Join lining to outer using an internal path.
        seam = dict(id="quilt"+half)
        for key,layer in (("a","O"),("b","I")):
            seam[key]=dict(pattern=layer+half, spans=[dict(path="quilt",start=["bar",0],end=["bar",1])])
        seams.append(seam)
    return dict(format="qianyi.garment",version=1,name="Cuff",
                units=dict(geometry="mm",translation="m",angles="rad"),
                fabrics=[dict(id="shell",weight=210,thickness=.35)],
                sketches=[dict(id="cuff",outline=outline,internal_lines=[quilt])],
                patterns=panels,sewings=seams)


def fit(api, height):
    api.data.mesh.rebuild()
    writes = []
    for panel in api.data.mesh.read_many(fields=["material_xy"]):  # Each instance has its own placement.
        u,v = panel["material_xy"].T
        angle = np.pi*(u if panel["name"].endswith("F") else 200-u)/200
        # Separate both layers before closing the welds, including the internal paths.
        radius = .2/np.pi + (.002 if panel["name"].startswith("O") else -.002)
        sign = 1 if panel["name"].endswith("F") else -1
        pos = np.column_stack((radius*np.cos(angle),sign*radius*np.sin(angle),.4+v*.001))
        writes.append(dict(owner=panel["owner"],mesh_signature=panel["mesh_signature"],
                           space="WORLD",vertices=pos,fixed=(v>=height-.01).astype(np.float32)))
    api.data.mesh.write_many(writes)
    api.poses.save(f"layout-{height}")
    before = api.sim.inspect()
    session = api.sim.prepare(solver="PDNewton",step_h=.0008,parameters={
        "bending_model":2, "constitutive_model_planar":1, "sewing_snap_dist":.011,
        "sewing_snap_max_dist":.018, "sewing_forced_connect_frame":0, "warm_start":2,
        "step_h":.0008, "pd_iters":7, "linear_iters":13, "base_spring_stiffness":1960.,
        "bending_k":.00001, "sewing_k":23500., "max_vel":.35, "gravity":-9.8,
        "query_radius":.0023, "smooth_times":3, "velocity_damping":17.,
        "vf_force_k":.42, "ee_force_k":.235, "ef_force_k":.76})
    collider = next(t for t in session["participants"] if t["role"]=="collider")
    xyz = np.array([list(v.co) for v in bpy.data.objects[collider["object"]].data.vertices])
    motion = dict(collider,vertices=xyz+[0.001,0,0])
    result = api.data.simulation.advance(session["run_id"],duration_s=1/24,targets=[motion])
    after = api.sim.inspect()
    pairs = api.data.sewing.read_many()
    owners = [(row["a"]["name"],row["b"]["name"]) for row in pairs]
    assert session["sewings"]==6 and result["substeps"]==53 and not after["nonfinite"]
    for sample in (before,after):
        assert sample["self_pairs"] == sample["collider_pairs"] == 0, sample
    assert after["max_gap_mm"] < .01 and after["strain_p99"] < .1, after
    saved = api.sim.configure(run_id=session["run_id"])
    assert saved["configuration_id"] == session["configuration_id"]
    return {"configuration_id":saved["configuration_id"],"height_mm":height,"before":before,"after":after,"owners":owners,
            "pairs":session["stitches"],"steps":result["substeps"]}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    folder=parser.parse_args(sys.argv[sys.argv.index("--")+1:]).out.resolve()
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use a fresh background session")
    folder.mkdir(parents=True,exist_ok=False)
    api = client()
    # Keep the installed extension enabled while clearing the startup scene.
    bpy.ops.wm.read_homefile(use_empty=True, load_ui=False)
    bpy.ops.mesh.primitive_cylinder_add(vertices=32,radius=.054,depth=.32,location=(0,0,.48))
    bpy.context.object.name = "Arm"
    api.data.simulation.register_collider("Arm")
    api.garments.import_spec(draft())
    first = fit(api,160)
    base = str(folder/"first.blend")
    bpy.ops.wm.save_as_mainfile(filepath=base)
    bpy.ops.wm.open_mainfile(filepath=base,load_ui=False)
    assert api.sim.parameters()["configuration_id"] == first["configuration_id"]
    sketch=api.patterns.export_spec("OF")["sketch"]
    sketch["outline"]["vertices"][2][1]=180
    sketch["outline"]["vertices"][3][1]=180
    sketch["outline"]["edges"][2]["points"]=[[100,188]]
    api.patterns.update_spec("OF",sketch)
    second = fit(api,180)
    assert first["owners"]==second["owners"]
    api.garments.save(folder/"revised.json")
    revised=str(folder/"revised.blend")
    bpy.ops.wm.save_as_mainfile(filepath=revised)
    bpy.ops.wm.open_mainfile(filepath=revised,load_ui=False)
    assert api.sim.parameters()["configuration_id"] == second["configuration_id"]
    api.data.mesh.rebuild()
    assert api.patterns.export_spec("OB")["sketch"]["outline"]["vertices"][2][1]==180
    assert len(api.data.sewing.read_many())==6
    (folder/"checks.json").write_text(json.dumps([first,second],indent=2,allow_nan=False),encoding="utf8")
    print("Cuff checks",first["pairs"],second["pairs"],second["after"],flush=True)


if __name__=="__main__":
    main()
