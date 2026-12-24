"""Run in a GUI Blender with Qianyi enabled. Optional --scene loads a test file read-only.

blender --gpu-backend vulkan --python tools/probe_2d_strokes.py -- --backend VULKAN
Use a disposable Blender process. The probe quits after the run.
"""
import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import bpy
import gpu
import numpy as np
from mathutils import Matrix

W, H = 1280, 800


def fixtures(rc):
    def make(name, pos, indices, points):
        def layer(kind, primitive, coords, idx, size, identifier):
            return rc.RenderLayer(name, kind, primitive, coords, indices=idx,
                                  colors=np.ones((len(coords), 4)), line_width=size, point_size=size,
                                  pick_ids=np.full(len(coords), identifier))
        line = layer(rc.LayerKind.OUTLINE, rc.Primitive.LINES, pos, indices, 3, 1)
        dot = layer(rc.LayerKind.VERTEX, rc.Primitive.POINTS, points, None, 11, 2)
        pick = rc.PickPlan((replace(line, line_width=9), replace(dot, point_size=15)), ())
        return rc.RenderPlan(name, 1, "EDGE", "", (line, dot), pick)
    yield make("control", [(10, 20), (1200, 385)], [(0, 1)], [(640, 600)])
    x = np.linspace(10, W - 10, 501)
    y = np.arange(200)[:, None] * 3.88 + 12 + 8 * np.sin(x / 48)
    pos = np.stack(np.broadcast_arrays(x, y), axis=-1).reshape(-1, 2)
    starts = np.arange(len(pos)).reshape(y.shape)[:, :-1].ravel()
    yield make("dense", pos, np.column_stack((starts, starts + 1)), pos[::100])


def draw_probe(plan, name, adapter, prefs, fb, rc, count, zoom=1.0):
    pos = np.concatenate([l.positions for l in plan.layers if len(l.positions)])
    center = (pos.min(0) + pos.max(0)) * .5
    scale = min((W - 30) / max(np.ptp(pos[:, 0]), 1), (H - 30) / max(np.ptp(pos[:, 1]), 1))
    if name in {"control", "dense"}:
        scale, center = 1., (W/2, H/2)
    scale *= zoom
    gpu.matrix.load_projection_matrix(Matrix((
        (2*scale/W, 0, 0, -2*center[0]*scale/W),
        (0, 2*scale/H, 0, -2*center[1]*scale/H),
        (0, 0, 1, 0), (0, 0, 0, 1))))

    def frame(pick=False):
        fb.clear(color=(0, 0, 0, 0))
        adapter.draw(bpy.context, plan, id_pass=pick)

    def pixels():
        return np.frombuffer(fb.read_color(0, 0, W, H, 4, 0, 'UBYTE'), np.uint8).reshape(H, W, 4).copy()

    colors, ids = [], []
    for smooth in (False, True):
        prefs.smooth_strokes = smooth
        frame()
        colors.append(pixels())
        frame(True)
        ids.append(pixels())
    different = int(np.any(ids[0] != ids[1], axis=2).sum())
    targets = np.unique(rc.decode_pick_colors(ids[0].reshape(-1, 4) / 255.))
    print("PICK", name, zoom, different, len(targets), flush=True)
    assert different == 0 and len(targets) > 1
    if name == "control" and zoom == 1:
        for target in (1, 2):
            y, x = np.where(ids[1][:, :, 3] == target)
            print("ID_BOUNDS", target, (x.min(), x.max(), y.min(), y.max()), len(y), flush=True)
        assert len(y) == 15 * 15 and ids[1][600, 640, 3] == 2 and ids[1][20, 10, 3] == 1
        for block in (colors[1][:400, :, 0], colors[1][550:, :, 0]):
            assert np.any((block > 0) & (block < 255)) and block.max() == 255
    if not count:
        return
    times = [[], []]
    for i in range(12):
        for smooth in (i % 2, 1 - i % 2):
            prefs.smooth_strokes = bool(smooth)
            frame()
            fb.read_color(0, 0, 1, 1, 4, 0, 'UBYTE')
            start = time.perf_counter()
            for _ in range(count):
                frame()
            fb.read_color(0, 0, 1, 1, 4, 0, 'UBYTE')
            times[smooth].append((time.perf_counter() - start) * 1000 / count)
    print("STROKES", json.dumps(dict(name=name, points=len(pos),
          median_ms=np.median(times, axis=1).tolist(), p95_ms=np.percentile(times, 95, axis=1).tolist(),
          changed_pixels=int(np.any(colors[0] != colors[1], axis=2).sum()))), flush=True)


def editor_probe(manager, tree, q, prefs, fb, count):
    """Include the mesh overlay, snapshot, cached plan, guides and live markers.

    Warm the batches before timing. Every transformed draw includes a fresh ID
    pass as it would on a pan. Fence each group with a one-pixel readback.
    """
    q.pattern_display_mode = 'MESH'
    ctx = bpy.context
    print('MESH', len(tree.patterns), sum(len(p.mesh_object.data.vertices)
          for p in tree.patterns if p.mesh_object), flush=True)
    for mode in ('EDGE', 'SEWING') if tree.sewings else ('EDGE',):
        q.edit_mode = mode
        snap = manager.snapshot_source.snapshot(tree, q)
        plan = manager.plan_builder.build(snap)
        pos = np.concatenate([layer.positions for layer in plan.layers if len(layer.positions)])
        scale = min((W - 30) / max(np.ptp(pos[:, 0]), 1), (H - 30) / max(np.ptp(pos[:, 1]), 1))
        center = (pos.min(0) + pos.max(0)) * .5

        def frame(i, moving):
            s = scale * (1 + .025 * i) if moving else scale
            gpu.matrix.load_projection_matrix(Matrix((
                (2*s/W, 0, 0, -2*center[0]*s/W + (.015*i if moving else 0)),
                (0, 2*s/H, 0, -2*center[1]*s/H),
                (0, 0, 1, 0), (0, 0, 0, 1))))
            fb.clear(color=(0, 0, 0, 0))
            manager._draw_batched(ctx, tree, q)
            if moving:
                fb.clear(color=(0, 0, 0, 1))
                manager.render_adapter.draw(ctx, manager.last_render_plan, id_pass=True)

        prefs.smooth_strokes = True
        frame(0, False)
        dense = [p for p in tree.patterns if getattr(p.mesh_renderer, 'batch_wire', None) is not None]
        print('DENSE_BATCHES', len(dense), flush=True)
        if dense:
            # Check the mesh interior at magnification, independently of the outline.
            panel = dense[0]
            x, y = panel.pattern_to_view_pos(panel.center)
            with gpu.matrix.push_pop_projection():
                gpu.matrix.load_projection_matrix(Matrix((
                    (24/W, 0, 0, -24*x/W), (0, 24/H, 0, -24*y/H),
                    (0, 0, 1, 0), (0, 0, 0, 1))))
                fb.clear(color=(0, 0, 0, 0))
                panel.mesh_renderer.draw_mesh_lines(False)
                # Vulkan reads every attachment channel. Always allocate the full RGBA buffer.
                rgba = fb.read_color(W//2-64, H//2-64, 128, 128, 4, 0, 'UBYTE')
                image = np.frombuffer(rgba, np.uint8).reshape(-1, 4)[:, 0]
                print("WIRE_PIXELS", image.min(), image.max(), len(np.unique(image)), flush=True)
                assert image.min() == 0 and image.max() > 100 and len(np.unique(image)) > 16
        for moving in (False, True):
            times = [[], []]
            for i in range(12):
                for aa in (i % 2, 1 - i % 2):
                    prefs.smooth_strokes = bool(aa)
                    frame(0, moving)
                    fb.read_color(0, 0, 1, 1, 4, 0, 'UBYTE')
                    start = time.perf_counter()
                    for j in range(count):
                        frame(j, moving)
                    fb.read_color(0, 0, 1, 1, 4, 0, 'UBYTE')
                    times[aa].append((time.perf_counter() - start) * 1000 / count)
            print("EDITOR", json.dumps(dict(mode=mode, moving=moving,
                  median_ms=np.median(times, axis=1).tolist(),
                  p95_ms=np.percentile(times, 95, axis=1).tolist())), flush=True)


def main(args):
    actual = gpu.platform.backend_type_get()
    print("GPU", actual, gpu.platform.renderer_get(), flush=True)
    assert actual == args.backend
    package = next(mod for mod in bpy.context.preferences.addons.keys()
                   if mod.split(".")[-1].lower() == "qianyi")
    addon = sys.modules[package]
    rc = addon.render_core
    if args.scene:
        bpy.ops.wm.open_mainfile(filepath=str(args.scene.resolve()), load_ui=False)
    prefs = bpy.context.preferences.addons[package].preferences
    original = prefs.smooth_strokes
    manager = addon.global_data.temp_draw_manager
    off = gpu.types.GPUOffScreen(W, H)
    try:
        with off.bind(), gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
            gpu.matrix.load_identity()
            gpu.state.depth_test_set('NONE')
            fb = gpu.state.active_framebuffer_get()
            def run(plan, name):
                for zoom in ((1, .45) if name == "control" else (1, 2.7, .45)):
                    draw_probe(plan, name, manager.render_adapter, prefs, fb, rc,
                               args.frames if zoom == 1 else 0, zoom)
            for plan in fixtures(rc):
                run(plan, plan.document_id)
            if args.dense_mm:
                prefs.smooth_strokes = True
                api = addon.qyapi
                api.projects.create("Dense")
                for i in range(2):
                    api.patterns.create([[0, 0], [360, 0], [360, 400], [0, 400]],
                                        name=f"panel{i}", granularity_mm=1.)
                api.data.mesh.rebuild()
                tree = next(t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree')
                tree.patterns[1].anchor = (420, 0)
                editor_probe(manager, tree, bpy.context.scene.qmyi, prefs, fb, args.editor or 4)
                assert all(p.mesh_renderer.batch_wire is not None for p in tree.patterns)
            if args.scene:
                tree = max((t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree'),
                           key=lambda t: len(t.patterns))
                q = bpy.context.scene.qmyi
                q.pattern_display_mode = 'WIREFRAME'
                for mode in ('EDGE', 'PATTERN', 'SEWING', 'ADD_SEWING1'):
                    if mode == 'SEWING' and not tree.sewings:
                        continue
                    if mode == 'ADD_SEWING1':
                        q.edit_mode = 'SEWING'
                        q.edit_sub_mode = mode
                    else:
                        q.edit_mode = mode
                    snap = manager.snapshot_source.snapshot(tree, q)
                    run(manager.plan_builder.build(snap), mode)
                if args.editor:
                    prefs.smooth_strokes = True
                    q.edit_sub_mode = 'EDGE_VERTEX'
                    editor_probe(manager, tree, q, prefs, fb, args.editor)
    finally:
        prefs.smooth_strokes = original
        off.free()
    print('STROKE_PROBE_PASS', flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["OPENGL", "VULKAN"], required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--scene", type=Path)
    source.add_argument("--dense-mm", action="store_true", help="Build two high-density cloth panels")
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--editor", type=int, default=0, help="Mesh-mode redraws per timing group")
    main(parser.parse_args(sys.argv[sys.argv.index("--")+1:]))
    bpy.app.timers.register(lambda: (bpy.ops.wm.quit_blender('EXEC_DEFAULT'), None)[1], first_interval=.2)
