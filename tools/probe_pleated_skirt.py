"""Headless knife pleat qualification. Use a blank factory scene and QYDP_PYD_DIR.

blender -b --factory-startup --python-exit-code 1 --python tools/probe_pleated_skirt.py -- --out output --strict --verify
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get('QYDP_PYD_DIR'):
    sys.path.insert(0, os.environ['QYDP_PYD_DIR'])

import Qianyi
from Qianyi import qyapi as api


def panel(name, xs, height, step):
    lower = np.column_stack((xs, np.zeros_like(xs)))
    upper = np.column_stack((xs[::-1], np.full_like(xs, height)))
    api.patterns.create(np.vstack((lower, upper)).tolist(), name=name, granularity_mm=step)


def make(args):
    if args.depth <= 0 or args.count < 3 or args.height <= 0 or args.step <= 0:
        raise ValueError("Positive depth, height and spacing and at least three pleats required")
    n = 1 if args.single else args.count
    p, d = args.waist / args.count, args.depth
    f = (p - d) / 2
    if f <= 0 or args.step > min(f, d*.5):
        raise ValueError(f"Pitch {p:g} mm with depth {d:g} mm needs a positive face and "
                         f"spacing at most {min(f, d*.5):g} mm")
    pitch = p + 2*d
    x = np.arange(n) * pitch
    y = np.arange(n) * p
    folds = np.column_stack((x + f + d, x + f + 2*d)).ravel()
    top = np.r_[np.column_stack((x, x + f, x + f + d, x + f + 2*d)).ravel(), n*pitch]
    band = np.r_[np.column_stack((y, y + f)).ravel(), n*p]
    api.projects.create("Knife pleats")
    panel("Skirt", top, args.height, args.step)
    panel("Band", band, 35., args.step)
    bpy.context.scene.qmyi.auto_rebuild_mesh = False
    for i, u in enumerate(folds):  # One RNA internal path per crease.
        api.patterns.add_internal_line("Skirt", [[float(u), 0.], [float(u), args.height]])
        api.patterns.set_edge_rest("Skirt", 0, path=i+1, fold_angle_rad=args.angle * (1 if i % 2 == 0 else -1))
    ids = {name: [e["id"] for e in api.patterns.export_spec(name)["sketch"]["outline"]["edges"]]
           for name in ("Skirt", "Band")}

    def side(name, edges, rev=False):
        # Ordered references are independent even when endpoints coincide.
        return dict(pattern=name, spans=[dict(path="outline", start=[ids[name][i], int(rev)],
                                             end=[ids[name][i], int(not rev)], reverse=rev)
                                         for i in edges])

    visible = np.column_stack((4*np.arange(n), 4*np.arange(n)+3)).ravel()
    rows = [dict(a=side("Skirt", 8*n-visible, True), b=side("Band", np.arange(2*n)))]
    if not args.single:
        for name, k in (("Skirt", 4*n), ("Band", 2*n)):  # Close each panel separately.
            rows.append(dict(a=side(name, [k]), b=side(name, [2*k+1], True)))
    api.sewings.create_many(rows)
    api.patterns.set_simulation_state("Band", "FROZEN")
    api.data.mesh.rebuild()
    bpy.context.scene.qmyi.auto_rebuild_mesh = True
    project = next(t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree')
    project.patterns[0].anchor = (-n*pitch/2, -args.height*.5)
    project.patterns[1].anchor = (-n*p/2, args.height*.5 + 40)
    return n, folds, pitch, f


def audit(args, n, pitch, f, cloth, belt, pairs):
    xy, uv = cloth["material_xy"], belt["material_xy"]
    body, band = xy[pairs[:, 0]], uv[pairs[:, 1]]
    tol = .001
    p, d = pitch - 2*args.depth, args.depth
    # Every exposed stitch advances at unit rate in material space.
    i = np.minimum(n-1, np.floor((body[:, 0]+tol)/pitch))
    local = body[:, 0] - pitch*i
    assert np.all((local <= f + tol) | (local >= f + 2*d - tol))
    expected = i*p + local - np.where(local > f + tol, 2*d, 0.)
    error = np.abs(expected-band[:, 0])
    assert error.max() <= tol, error.max()
    np.testing.assert_allclose(body[:, 1], args.height, atol=tol)
    np.testing.assert_allclose(band[:, 1], 0, atol=tol)
    assert np.all(np.diff(body[:, 0]) > tol)
    assert np.all(np.diff(band[:, 0]) >= -tol)
    assert len(np.unique(pairs, axis=0)) == len(pairs)
    stations = np.flatnonzero(np.diff(pairs[:, 1]) == 0)
    np.testing.assert_allclose(band[stations, 0], np.arange(n)*p + f, atol=tol)
    np.testing.assert_allclose(body[stations+1, 0] - body[stations, 0], 2*d, atol=tol)
    top_ids = np.flatnonzero(abs(uv[:, 1]) < tol)
    np.testing.assert_array_equal(np.unique(pairs[:, 1]), top_ids)
    top_ids = np.flatnonzero(abs(xy[:, 1]-args.height) < tol)
    x = xy[top_ids, 0]
    local = x - pitch*np.minimum(n-1, np.floor((x+tol)/pitch))
    exposed = (local <= f+tol) | (local >= f+2*d-tol)
    np.testing.assert_array_equal(np.sort(pairs[:, 0]), top_ids[exposed])
    if not args.single:
        for idx, material in enumerate((xy, uv), 1):  # Check both vertical seams independently.
            i, j = np.asarray(api.data.sewing.read(idx)["pairs"]).T
            np.testing.assert_allclose(material[i, 0], material[:, 0].max(), atol=tol)
            np.testing.assert_allclose(material[j, 0], 0., atol=tol)
            np.testing.assert_allclose(material[i, 1], material[j, 1], atol=tol)
            assert np.all(np.diff(material[i, 1]) > tol)
    sections = api.data.sewing.read(0)
    counts = [[len(row["indices"]) for row in sections[s]["sections"]] for s in ("a", "b")]
    assert counts[0] == counts[1] and len(counts[0]) == 2*n
    assert len(stations) == n
    project = next(t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree')
    lengths = [s.absolute_length() for panel in project.patterns
               for edge in panel.require_sketch().all_edges() for s in edge.raw_sections()]
    assert min(lengths) > tol
    np.savetxt(args.out/"waist.csv", np.column_stack((pairs, body, band, error)), delimiter=",",
               fmt=("%d", "%d", "%.6f", "%.6f", "%.6f", "%.6f", "%.9f"),
               header="body_id,band_id,body_x,body_y,band_x,band_y,error_mm", comments="")
    print("AUDIT", n, len(stations), len(pairs), len(np.unique(pairs[:, 1])), error.max(), min(lengths), flush=True)
    return dict(mouths=len(stations), pairs=len(pairs), band_points=len(np.unique(pairs[:, 1])),
                max_error_mm=float(error.max()), shortest_section_mm=float(min(lengths)))


def initial(args, material, pitch, body):
    u, v = material.astype(float).T
    p = args.waist / args.count
    x = u * (p / pitch) if body else u
    z = v + 850. - (args.height if body else 0.)
    # The sinusoidal control has no backward turn in the material coordinate.
    normal = args.seed * np.sin(2*np.pi*u / pitch) if body else np.zeros_like(u)
    if body and args.placement == "flat":
        if not args.single:
            raise ValueError("A flat, uncompressed start is only defined for one repeat")
        x = u - args.depth
        normal = np.zeros_like(u)
        z -= 5.
    if body and args.placement == 'guide':
        d = args.depth
        f = (p - d) * .5
        # Give each repeat a shallow valley and ridge. Blend the exposed
        # material into its sewn coordinates close to the waistband.
        station = np.minimum(np.floor(u/pitch), (1 if args.single else args.count)-1)
        along = u - station*pitch
        top = np.clip(1.-(args.height-v)/30., 0., 1.)
        a = np.array([0, f, f+d, f+2*d, pitch])
        free = np.interp(along, a, [0, f, f+.75*d, f+.25*d, p])
        waist = np.interp(along, a, [0, f, f+.9*d, f, p])
        x = station*p + free*(1-top) + waist*top
        z_free = np.interp(along, a, [0, -.65, -1., 1., 0])
        z_top = np.interp(along, [0, f, f+.5*d, f+d, f+1.5*d, f+2*d, pitch],
                          [0, 0, -.85, -1., -.15, 0, 0])
        normal = args.seed * ((1-top)*z_free + top*z_top)
    if args.single:
        return np.column_stack((x, -normal, z))
    radius = args.waist / (2*np.pi)
    theta = x / radius
    return np.column_stack(((radius+normal)*np.cos(theta), (radius+normal)*np.sin(theta), z))


def hinges(mesh, folds, height):
    """Identify all prescribed hinges from material geometry, even for zero targets."""
    xy = mesh["material_xy"].astype(float)
    tri = mesh["triangles"]
    a, b, c = np.concatenate((tri, np.roll(tri, 1, axis=1), np.roll(tri, 2, axis=1))).T
    k = np.searchsorted(folds, xy[a, 0] + .001) - 1
    take = ((k >= 0) & (abs(xy[a, 0]-folds[k]) < .001) & (abs(xy[b, 0]-folds[k]) < .001))
    lo = np.where(xy[a, 1] < xy[b, 1], a, b)[take]
    hi = np.where(xy[a, 1] < xy[b, 1], b, a)[take]
    order = np.lexsort((xy[c[take], 0], hi, lo))
    ids = np.stack((lo, hi, c[take], k[take]), axis=1)[order].reshape(-1, 2, 4)
    assert np.array_equal(ids[:, 0, :2], ids[:, 1, :2])
    lo, hi, left, which = ids[:, 0].T
    right = ids[:, 1, 2]
    assert np.all((xy[left, 0] < folds[which]) & (xy[right, 0] > folds[which]))
    coverage = np.bincount(which, weights=xy[hi, 1]-xy[lo, 1], minlength=len(folds))
    np.testing.assert_allclose(coverage, height, atol=.001)
    mid = abs((xy[lo, 1]+xy[hi, 1])*.5 - height*.5) <= max(6., height*.05)
    assert np.unique(which[mid]).size == len(folds)
    return lo[mid], hi[mid], left[mid], right[mid], which[mid]


def signed_folds(frames, data):
    """Positive when both adjacent panels bend towards the material front."""
    lo, hi, left, right, which = data
    axis = frames[:, hi] - frames[:, lo]
    axis /= np.maximum(np.linalg.norm(axis, axis=-1, keepdims=True), 1e-10)
    l = np.cross(axis, frames[:, left]-frames[:, lo])
    r = np.cross(frames[:, right]-frames[:, lo], axis)
    angle = np.arctan2((np.cross(r, l)*axis).sum(-1), (l*r).sum(-1))
    # Ragged crease groups can contain different numbers of mesh edges.
    return np.stack([np.median(angle[:, which == k], axis=1)
                     for k in range(which.max()+1)], axis=1)


def simulate(args, report, cloth, belt, pairs, folds, pitch):
    xy, uv = cloth["material_xy"], belt["material_xy"]
    data = hinges(cloth, folds, args.height)
    before = initial(args, xy, pitch, True)
    support = initial(args, uv, pitch, False)
    if args.placement == "guide":
        # Exactly coincident closure vertices avoid a sin(2*pi) residual
        # in the strict solver's first stitch sweep.
        if not args.single:
            for idx, pos in enumerate((before, support), 1):  # One side closure per mesh.
                i, j = api.data.sewing.read(idx)["pairs"].T
                pos[i] = pos[j]
        before[pairs[:, 0]] = support[pairs[:, 1]]
    # A separate closure test starts with a finite gap even for the guided pose.
    before[:, 2] -= args.gap
    initial_gaps = np.linalg.norm(before[pairs[:, 0]] - support[pairs[:, 1]], axis=1)
    if args.placement == "guide":
        np.testing.assert_allclose(initial_gaps, args.gap, atol=1e-6)
    for snap, pos in ((cloth, before), (belt, support)):  # Two separate Blender objects.
        api.data.mesh.write(snap, vertices=pos*.001, matrix_world=np.eye(4))
    bpy.context.view_layer.update()
    config = dict(ground=False, bending_model=2, bending_k=args.bending, pd_iters=args.iters,
                  velocity_damping=args.damping, max_vel=2., query_radius=.002)
    if args.activation is not None:
        config["sewing_forced_connect_frame"] = args.activation
    print("START", config, flush=True)
    config["planar_dat"] = args.strict
    api.sim.configure(solver="PDNewton", step_h=args.dt, parameters=config)
    initial_hits = api.sim.check_intersections(scene=True)["crossings"]
    print("INITIAL", initial_hits, flush=True)
    run = api.sim.prepare()
    offsets = {r["object"]: r["vertex_offset"] for r in run["participants"]}
    assert set(offsets) == {"Skirt", "Band"}
    assert run["stitches"] == sum(len(row["pairs"]) for row in
                                   (api.data.sewing.read(i) for i in range(run["sewings"])))
    print("RUN", offsets, run["stitches"], flush=True)
    steps = int(math.ceil(args.seconds/args.dt))
    checks, samples, elapsed = [], [], 0.
    block = args.check_every or steps
    try:
        for start in range(0, steps, block):  # Interleave native steps with explicit diagnostic reads.
            result = api.data.simulation.advance(run["run_id"], substeps=min(block, steps-start),
                                                 sample_every=max(1, steps//100), measure_fixed=True)
            elapsed += result["wall_time_s"]
            samples.extend(result["samples"])
            hit = api.sim.check_intersections()
            checks.append([result["total_substeps"], int(hit["crossings"]), int(hit["degenerate"])])
    except api.QyapiError as error:
        print("FAILED", error.as_dict(), flush=True)
        failure = dict(error=error.as_dict(), passed_checks=checks, config=config,
                       options={k: v for k, v in vars(args).items() if k != "out"})
        (args.out/"failure.json").write_text(json.dumps(failure, indent=2), encoding="utf8")
        raise
    all_frames = np.stack([s["vertices"] for s in samples]).astype(float)*1000
    assert np.isfinite(all_frames).all()
    body = all_frames[:, offsets["Skirt"]:offsets["Skirt"]+len(xy)]
    band = all_frames[:, offsets["Band"]:offsets["Band"]+len(uv)]
    angles = signed_folds(body, data)
    tail = angles[[s["step"] >= .9*steps for s in samples]]
    final = np.median(tail, axis=0)
    gaps = np.linalg.norm(body[:, pairs[:, 0]] - band[:, pairs[:, 1]], axis=-1)
    all_gaps = [gaps]
    if not args.single:
        for idx, panel in enumerate((body, band), 1):  # Side closure of each panel.
            i, j = np.asarray(api.data.sewing.read(idx)["pairs"]).T
            all_gaps.append(np.linalg.norm(panel[:, i]-panel[:, j], axis=-1))
    gap = np.column_stack(all_gaps)[-1]
    expected = np.tile([1., -1.], len(folds)//2)
    success = np.all((tail*expected).reshape(len(tail), -1, 2) > 0, axis=(0, 2))
    edge = cloth["edges"]
    stretch = np.linalg.norm(np.diff(body[-1, edge], axis=1), axis=2).ravel()
    stretch /= np.linalg.norm(np.diff(xy[edge], axis=1), axis=2).ravel()
    import Qianyi_DP
    marked = np.array(Qianyi_DP.simulator.check_intersections(mark=True)["marked_vertices"], dtype=int)
    marked -= offsets["Skirt"]
    marked = marked[(marked >= 0) & (marked < len(xy))]
    depths = args.height - xy[marked, 1]
    print("HITS depth", np.percentile(depths, [0, 50, 90, 100]) if len(depths) else [], flush=True)
    motion = np.linalg.norm(body[-1]-before, axis=1)
    print("ANGLES", np.round(final, 2), flush=True)
    print("STATUS", result["fixed_drift"], flush=True)
    report.update(initial_hits=initial_hits, steps=steps, seconds=result["step_h_s"]*steps, wall=elapsed,
                  initial_waist_max=float(initial_gaps.max()),
                  peak_sampled_hits=max(row[1] for row in checks), sampled_max_gap=float(max(g.max() for g in all_gaps)),
                  gap95=float(np.percentile(gap, 95)), gap_max=float(gap.max()),
                  waist_max=float(gaps[-1].max()), hits=int(hit["crossings"]), degenerate=int(hit["degenerate"]),
                  median_motion=float(np.median(motion)), pairs_ok=int(success.sum()),
                  median_signed=float(np.median(final*expected)), fixed_drift=result["fixed_drift"]["max_mm"],
                  stretch99=float(np.percentile(stretch, 99)), stretch_max=float(stretch.max()),
                  marked=len(marked), deep=int(np.sum(depths>2*args.step)))
    print("RESULT", json.dumps(report), flush=True)
    material = bpy.data.objects['Skirt'].qmyi_simulation_props.pattern.fabric
    report.update(angles=final.tolist(), initial_angles=signed_folds(before[None], data)[0].tolist(),
                  checks=checks, vertices=run["vertices"], triangles=run["triangles"], stitches=run["stitches"],
                  material=dict(thickness=material.thickness, weight=material.weight, friction=material.friction,
                                bending=list(material.bending), stretch=list(material.stretch)),
                  parameters=api.sim.parameters("run")["parameters"],
                  options={k: v for k, v in vars(args).items() if k != 'out'})
    np.savez_compressed(args.out/"shape.npz", xy=xy, uv=uv, folds=folds, pairs=pairs,
                        tri=cloth["triangles"], band_tri=belt["triangles"], body=body[-1], band=band[-1],
                        before=before, angles=angles, waist_gaps=gaps, marked=marked)
    (args.out/"metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if args.verify:
        assert result["fixed_drift"]["fixed_vertices"] == len(uv) and report["fixed_drift"] < .001
        assert report["degenerate"] == 0 and report["gap95"] <= args.step
        assert report["seconds"] >= 1-1e-7 and report["median_motion"] > .1
        assert report["initial_hits"] == report["peak_sampled_hits"] == 0
        assert not any(row[2] for row in checks)
        if args.angle != 0:
            assert success.mean() >= .90 and report["median_signed"] > 1.
        else:
            assert np.max(abs(final)) < 1.
        print("PASS", flush=True)
    if args.save:
        for name in ('Cube', 'Light', 'Camera'):  # Only the factory scene of this disposable process.
            obj = bpy.data.objects.get(name)
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
        bpy.ops.wm.save_as_mainfile(filepath=str((args.out/"Skirt.blend").resolve()), copy=True)


def main(args):
    args.out.mkdir(parents=True, exist_ok=True)
    n, folds, pitch, f = make(args)
    cloth, belt = [api.data.mesh.read(name, ["material_xy", "edges", "triangles", "angles", "matrix_world"])
                   for name in ("Skirt", "Band")]
    pairs = np.asarray(api.data.sewing.read(0)["pairs"])
    xy, uv = cloth["material_xy"], belt["material_xy"]
    print("MESH", len(xy), len(uv), len(pairs), np.unique(cloth['angles']), flush=True)
    report = audit(args, n, pitch, f, cloth, belt, pairs)
    (args.out/"audit.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if args.seconds > 0:
        simulate(args, report, cloth, belt, pairs, folds, pitch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--single", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--seconds", type=float, default=1.)
    parser.add_argument("--seed", type=float, default=3., help="Normal offset amplitude in mm")
    parser.add_argument("--placement", choices=("flat", "sine", "guide"), default="guide")
    parser.add_argument("--check-every", type=int, default=1, help="Check contacts every N substeps, 0 for final only")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--gap", type=float, default=0., help="Initial vertical waist separation in mm")
    parser.add_argument("--activation", type=int, help="Override the seam activation frame")
    parser.add_argument("--dt", type=float, default=.002)
    parser.add_argument("--bending", type=float, default=.0002)
    parser.add_argument("--damping", type=float, default=4.)
    parser.add_argument("--iters", type=int, default=3)
    parser.add_argument("--count", default=24, type=int)
    parser.add_argument("--waist", default=720., type=float)
    parser.add_argument("--height", default=600., type=float)
    parser.add_argument("--depth", default=10., type=float)
    parser.add_argument("--step", default=5., type=float)
    parser.add_argument("--angle", default=2.5, type=float)
    options = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    if not 0 <= options.gap or not 0 <= options.angle <= math.pi:
        parser.error("Use a nonnegative gap and a fold magnitude between 0 and pi")
    if options.verify and options.check_every != 1:
        parser.error("Verification requires contact checks after every substep")
    if options.dt <= 0 or options.check_every < 0 or options.seconds < 0 or (options.verify and options.seconds < 1):
        parser.error("Use a positive step, nonnegative interval and at least one second for verification")
    if bpy.data.filepath or not bpy.app.background:
        raise RuntimeError("Use a blank background process")
    Qianyi.register()
    main(options)
