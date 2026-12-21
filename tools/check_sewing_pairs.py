"""Material-space checks for the sewing payload in a fresh Blender session.

    blender -b --factory-startup --python-exit-code 1 --python tools/check_sewing_pairs.py

Make the matching Qianyi_DP build importable or set QYDP_PYD_DIR. No scene
or external data is needed. Expected positions come from the authored
dimensions, independently of the section walker and the stitch builder.
Append -- --sweep to compare 700 additional mirrored sampling grids.
"""

import os
from pathlib import Path
import random
import sys
import unittest

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if os.environ.get("QYDP_PYD_DIR"):
    sys.path.insert(0, os.environ["QYDP_PYD_DIR"])

import Qianyi
from Qianyi import qyapi
from Qianyi.qyapi._address import project_or_refuse
from Qianyi.qyapi.errors import QyapiError
from Qianyi.model import sewing_geometry
from Qianyi.model.section import sample_segments
from Qianyi.model.symmetry import mirrored_seam
from Qianyi.model.sewing import calc_sewing_span_render_points, side_sections
from Qianyi.operators._2d_divide_edge import divide_edges


def fresh():
    qyapi.projects.create(f"Pairs{len(bpy.data.node_groups)}")
    return project_or_refuse()


def panel(project, name, width=120, *, split=False, step=12, points=None):
    if points is None:
        points = [(0, 0), (width, 0), (width, 96), (0, 96)]
        if split:
            points.insert(1, (width / 2, 0))
    qyapi.patterns.create(points, name=name, granularity_mm=step, project=project.name)


def panels(project, names="AB", widths=None, **options):
    # Adding another pattern may relocate every RNA wrapper in the collection.
    for index, name in enumerate(names):
        if widths is not None:
            options["width"] = widths[index]
        panel(project, name, **options)
    return list(project.patterns)


def interval(edge, start=0., end=1.):
    return (edge, start, edge, end, start > end)


def sew(project, a, b, left, right):
    seam = project.add_sewing_spans(left, right, pattern1=a, pattern2=b)
    if seam is None:
        raise AssertionError(project.last_sewing_error)
    return seam


def positions(pattern, indices):
    xy = pattern.mesh_object.qmyi_simulation_props.get_pattern_vertices()
    if np.any(indices < 0) or np.any(indices >= len(xy)):
        raise AssertionError(f"Stitch outside {pattern.name}'s mesh")
    return xy[indices].astype(float) * 1000.


def material_pairs(project):
    rows = project.setup_sewings_for_simulation()
    if len(rows) != len(project.sewings):
        raise AssertionError("Missing seam payload")
    result = []
    for seam_index, (seam, row) in enumerate(zip(project.sewings, rows)):
        ids = row['stitches']
        public = qyapi.data.sewing.read(seam_index, project=project.name)
        np.testing.assert_array_equal(public["pairs"], ids)
        assert public["a"]["owner"]["id"] == seam.side1.pattern.global_uuid
        assert public["b"]["owner"]["id"] == seam.side2.pattern.global_uuid
        result.append((positions(seam.pattern1, ids[:, 0]), positions(seam.pattern2, ids[:, 1])))
    return result


def same(actual, expected):
    np.testing.assert_allclose(actual, expected, rtol=0, atol=0.0002)


class SewingPairs(unittest.TestCase):
    def test_pleats_end_at_sewn_vertices(self):
        # Two separate tabs at the waist. Only the skirt has pleat lines.
        project = fresh()
        pts = [(0, 0), (48, 0), (72, 0), (120, 0),
               (120, 96), (72, 96), (48, 96), (0, 96)]
        panels(project, points=pts)
        qyapi.patterns.add_internal_line("A", [(48, 0), (48, 96)])
        qyapi.patterns.add_internal_line("A", [(72, 96), (72, 0)])
        for name in ("A", "B"):
            qyapi.patterns.copy(name, mirror=True, anchor=(240, 0))
        for a, b in (project.patterns[:2], project.patterns[2:]):
            sew(project, a, b, [interval(a.edges[i]) for i in (0, 2)],
                [interval(b.edges[i], 1, 0) for i in (6, 4)])
        rows = material_pairs(project)
        self.assertEqual(len(rows), 2)
        for x, y in rows:
            same(x[:, 0], [0, 12, 24, 36, 48, 72, 84, 96, 108, 120])
            same(x[:, 0], y[:, 0])
            same(x[:, 1], 0)
            same(y[:, 1], 96)
        for edge in project.patterns[0].require_sketch().all_edges():
            self.assertEqual(len(edge.raw_sections()), 1)

    def test_crossing_at_polyline_joint(self):
        project = fresh()
        a, b = panels(project, widths=(120, 168))
        qyapi.patterns.add_internal_line("A", [(-24, 48), (0, 48), (120, 48), (144, 48)])
        line = a.internal_lines[0]
        pieces = a.require_sketch().line_sections(line)
        self.assertEqual([p.outsize for p in pieces], [True, False, True])
        for piece in pieces:
            self.assertLess(piece.start_pos, piece.end_pos)
        sew(project, a, b, [(line.edges[2], 1., line.edges[0], 0., True)], [interval(b.edges[0])])
        x, y = material_pairs(project)[0]
        same(x[:, 0], np.arange(120, -1, -12))
        same(y[:, 0], np.arange(24, 145, 12))

    def test_open_line_ending_on_boundary(self):
        for x, outside in ((-36, True), (36, False)):
            with self.subTest(outside=outside):
                project = fresh()
                panel(project, "A")
                qyapi.patterns.add_internal_line("A", [(x, 48), (0, 48)])
                sketch = project.patterns[0].require_sketch()
                pieces = sketch.line_sections(sketch.internal_lines[0])
                self.assertEqual([p.outsize for p in pieces], [outside])
                self.assertEqual([len(e.raw_sections()) for e in sketch.edges], [1, 1, 1, 2])

    def test_internal_joint_does_not_cut_a_zero_length_tail(self):
        project = fresh()
        panel(project, "A")
        qyapi.patterns.add_internal_line("A", [(12, 48), (60, 48), (108, 48)])
        qyapi.patterns.add_internal_line("A", [(60, 12), (60, 84)])
        sketch = project.patterns[0].require_sketch()
        for line in sketch.internal_lines:
            parts = sketch.line_sections(line)
            self.assertEqual(len(parts), 2)
            self.assertIs(parts[1].prev, parts[0])
            self.assertTrue(all(p.absolute_length() > 0 and not p.outsize for p in parts))

    def test_touching_joint_keeps_both_sides_of_the_turn(self):
        for x, outside in ((24, False), (-24, True)):
            with self.subTest(outside=outside):
                project = fresh()
                panel(project, "A")
                qyapi.patterns.add_internal_line("A", [(x, 24), (0, 48), (x, 72)])
                sketch = project.patterns[0].require_sketch()
                pieces = sketch.line_sections(sketch.internal_lines[0])
                self.assertEqual([p.outsize for p in pieces], [outside, outside])

    def test_real_cut_near_either_end(self):
        project = fresh()
        panel(project, "A")
        for x in (1, 119):
            qyapi.patterns.add_internal_line("A", [(x, 0), (x, 96)])
        sketch = project.patterns[0].require_sketch()
        for edge in (sketch.edges[0], sketch.edges[2]):
            pieces = edge.raw_sections()
            same([p.absolute_length() for p in pieces], [1, 118, 1])
            for p in pieces:
                self.assertIs(p.next.prev, p)
                self.assertIs(p.prev.next, p)

    def test_short_end_pieces_use_the_same_tolerance(self):
        project = fresh()
        panel(project, "A")
        sketch = project.patterns[0].require_sketch()
        sketch.recreate_sections()
        edge = sketch.edges[0]
        # Two sub-0.5 mm tails and a genuine midpoint. Include endpoints
        # slightly outside the interval, as with accumulated float lengths.
        cuts = [(t, 0) for t in (-1e-7, .002, .5, .5, .998, 1.0000001)]
        sketch._split_section(edge.section_start, cuts)
        self.assertEqual([(s.start_pos, s.end_pos) for s in edge.raw_sections()],
                         [(0., .5), (.5, 1.)])

    def test_directions_across_a_shared_vertex(self):
        for ra in (False, True):
            for rb in (False, True):
                with self.subTest(first=ra, second=rb):
                    project = fresh()
                    a, b = panels(project, split=True)

                    def run(p, reverse):
                        return [(p.edges[1], 1., p.edges[0], 0., True)] if reverse else [
                            (p.edges[0], 0., p.edges[1], 1., False)]

                    sew(project, a, b, run(a, ra), run(b, rb))
                    x, y = material_pairs(project)[0]
                    grid = np.arange(0, 121, 12)
                    same(x[:, 0], grid[::-1] if ra else grid)
                    same(y[:, 0], grid[::-1] if rb else grid)

    def test_many_to_many_mixed_directions(self):
        # Both sides cover 120 mm. The two breaks on B are at 24 and 72 mm,
        # the one break on A at 48 mm. Each gap needs both facing vertices.
        project = fresh()
        a, b = panels(project, width=192)
        left = [interval(a.edges[0], 0, .25), interval(a.edges[0], .875, .5)]
        right = [interval(b.edges[0], .875, .75), interval(b.edges[0], 0, .25),
                 interval(b.edges[0], .625, .375)]
        seam = sew(project, a, b, left, right)
        expected_a = [0, 12, 24, 24, 36, 48, 168, 156, 144, 144, 132, 120, 108, 96]
        expected_b = [168, 156, 144, 0, 12, 24, 24, 36, 48, 120, 108, 96, 84, 72]
        for reverse in (False, True):
            if reverse:
                for side in seam.sides:
                    side.turn_round()
                project.sewings_changed([a, b])
            x, y = material_pairs(project)[0]
            same(x[:, 0], expected_a[::-1] if reverse else expected_a)
            same(y[:, 0], expected_b[::-1] if reverse else expected_b)

    def test_gather_and_two_coincident_breaks(self):
        # Different lengths and resolutions. Both sides change runs together.
        # At a gap pair only the two ends and then the two starts.
        project = fresh()
        panel(project, "A", width=240, step=12)
        panel(project, "B", width=120, step=4)
        a, b = project.patterns
        sew(project, a, b, [interval(a.edges[0], 0, .25), interval(a.edges[0], 1, .5)],
            [interval(b.edges[0], .25, 0), interval(b.edges[0], .5, 1)])
        x, y = material_pairs(project)[0]
        same(x[:, 0], np.r_[np.linspace(0, 60, 9), np.linspace(240, 120, 16)])
        same(y[:, 0], np.r_[np.linspace(30, 0, 9), np.linspace(60, 120, 16)])

    def test_mirrored_partial_after_split_and_divide(self):
        project = fresh()
        pts = [(40, -20), (240, -20), (240, 100), (40, 100)]
        a, b = panels(project, points=pts)
        for p in (a, b):
            qyapi.patterns.symmetry(p.name, "Y", "RIGHT")
        sew(project, a, b, [interval(a.edges[2], .9, .2)], [interval(b.edges[2], .2, .9)])
        qyapi.sewings.mirror(0)
        for stage in ("original", "split", "divide"):
            with self.subTest(stage=stage):
                progress = np.arange(0, 85, 12)
                if stage == "split":
                    qyapi.patterns.add_point("A", 2, [240, 16])
                if stage == "divide":
                    divide_edges(b, [2], parts=3)
                    progress = np.array([0, 8, 16, 26, 36, 46, 56, 64, 72, 84])
                rows = material_pairs(project)
                self.assertEqual(len(rows), 2)
                for (x, y), column in zip(rows, (240, 40)):
                    same(x[:, 0], column)
                    same(y[:, 0], column)
                    same(88 - x[:, 1], progress)
                    same(y[:, 1] - 4, progress)

    def test_repeated_split_of_a_reversed_partner(self):
        project = fresh()
        a, b, c, d = panels(project, "ABCD", (120, 120, 60, 30))
        sew(project, a, b, [interval(a.edges[0])], [interval(b.edges[0], 1, 0)])
        sew(project, a, c, [interval(a.edges[0], 0, .5)], [interval(c.edges[0])])
        sew(project, b, d, [interval(b.edges[0], .75, 1)], [interval(d.edges[0])])
        for x, y in material_pairs(project):
            self.assertGreater(len(x), 1)
        for p, end in ((a, 30), (b, 90), (c, 30)):
            self.assertTrue(any(abs(float(s.end_pos * s.edge.length) - end) < .0002
                                for s in p.sections_for_edge(None, 0)), p.name)
        ab, ac, bd = material_pairs(project)
        same(ab[0][:, 0], 120 - ab[1][:, 0])
        same(ac[0][:, 0], ac[1][:, 0])
        same(bd[0][:, 0], 90 + bd[1][:, 0])

    def test_merge_groups_through_reversed_member(self):
        project = fresh()
        a, b, c, d, e = panels(project, "ABCDE")
        sew(project, a, b, [interval(a.edges[0])], [interval(b.edges[0])])
        sew(project, c, d, [interval(c.edges[0])], [interval(d.edges[0], 1, 0)])
        sew(project, b, d, [interval(b.edges[0])], [interval(d.edges[0])])
        sew(project, a, e, [interval(a.edges[0], 0, .25)], [interval(e.edges[0], 0, .25)])
        project.calc_all_sewings_sections()
        for p, fraction in ((a, .25), (b, .25), (c, .75), (d, .25)):
            self.assertAlmostEqual(p.sections_for_edge(None, 0)[0].end_pos, fraction, msg=p.name)
        ab, cd, bd, ae = material_pairs(project)
        same(ab[0], ab[1])
        same(cd[0][:, 0], 120 - cd[1][:, 0])
        same(bd[0], bd[1])
        same(ae[0], ae[1])

    def test_loop_with_internal_line(self):
        project = fresh()
        a, b = panels(project)
        qyapi.patterns.add_internal_line("A", [(24, 24), (96, 24)])
        seam = sew(project, a, b, [interval(a.edges[0], .5, .5)],
                   [interval(b.edges[0], .5, .5)])
        x, y = material_pairs(project)[0]
        same(x, y)
        self.assertEqual(len(x), 37)
        same(x[0], x[-1])
        points = calc_sewing_span_render_points(seam.side1.spans[0])
        same(np.linalg.norm(np.diff(points, axis=0), axis=1).sum(), 432)
        for reverse in (False, True):
            span = seam.side1.spans[0]
            span.reverse = reverse
            run, start, travel = sewing_geometry.span_run(span)
            self.assertEqual(travel, -432 if reverse else 432)
            preview = sewing_geometry.run_from(run, start, travel)
            same(preview["polyline"][-1], preview["end_point"])
            same(np.linalg.norm(np.diff(preview["polyline"], axis=0), axis=1).sum(), 432)

    def test_clipped_internal_line(self):
        project = fresh()
        a, b = panels(project, widths=(120, 168))
        qyapi.patterns.add_internal_line("A", [(-24, 48), (36, 48), (144, 48)])
        line = a.internal_lines[0]
        sew(project, a, b, [(line.edges[1], 1., line.edges[0], 0., True)], [interval(b.edges[0])])
        x, y = material_pairs(project)[0]
        same(x[:, 0], np.arange(120, -1, -12))
        same(x[:, 1], 48.)
        same(y[:, 0], np.arange(24, 145, 12))

    def test_failed_edit_keeps_grid_and_references(self):
        project = fresh()
        a, b = panels(project, width=200)
        sew(project, a, b, [interval(a.edges[0])], [interval(b.edges[0], 1, 0)])
        original = material_pairs(project)[0]
        rejected = project.add_sewing_spans([interval(a.edges[0], .25, .75)],
                                            [interval(b.edges[0], .75, .25)],
                                            pattern1=a, pattern2=b)
        self.assertIsNone(rejected)
        # Two different parameters can resolve to one section boundary. This
        # short run must never be interpreted as a turn around the whole panel.
        rejected = project.add_sewing_spans([interval(a.edges[1], .5, .500001)],
                                            [interval(b.edges[1])], pattern1=a, pattern2=b)
        self.assertIsNone(rejected)
        self.assertIn("too close", project.last_sewing_error)
        with self.assertRaises(QyapiError):
            qyapi.sewings.add_span(0, 1, "B", 2)
        self.assertEqual(len(project.sewings), 1)
        self.assertEqual(len(project.sewings[0].side1.spans), 1)
        self.assertEqual(len(qyapi.sewings.of("A")["sewings"]), 1)
        for p in (a, b):
            self.assertFalse(p.mesh_pending)
            self.assertEqual(len(p.sections_for_edge(None, 0)), 1)
        same(material_pairs(project)[0], original)

    def test_reorder_and_remove_runs(self):
        project = fresh()
        a, b = panels(project, width=192)
        sew(project, a, b, [interval(a.edges[0], 0, .25)], [interval(b.edges[0], 0, .5)])
        qyapi.sewings.add_span(0, 1, "A", 0, pos1=1., pos2=.75, reverse=True)
        qyapi.sewings.move_span(0, 1, 1, -1)
        x, y = material_pairs(project)[0]
        same(x[:, 0], [192, 180, 168, 156, 144, 0, 12, 24, 36, 48])
        same(y[:, 0], [0, 12, 24, 36, 48, 48, 60, 72, 84, 96])
        qyapi.sewings.remove_span(0, 1, 0)
        x, y = material_pairs(project)[0]
        same(x[:, 0], np.arange(0, 49, 6))
        same(y[:, 0], np.arange(0, 97, 12))

    def test_step_tolerance(self):
        self.assertEqual(sample_segments(11.999999, 12.), 1)
        self.assertEqual(sample_segments(12.000002, 12.), 1)
        self.assertEqual(sample_segments(12.001, 12.), 2)
        self.assertEqual(sample_segments(0.000001, 12.), 1)

    def test_curved_partial_with_different_subdivisions(self):
        project = fresh()
        a, b = panels(project, points=[(40, -20), (240, -20), (240, 100), (40, 100)])
        for p in (a, b):
            qyapi.patterns.symmetry(p.name, "Y", "RIGHT")
            qyapi.patterns.set_handle(p.name, 2, 1, xy=[315, 20], type="FREE")
            qyapi.patterns.set_handle(p.name, 2, 2, xy=[195, 45], type="FREE")
        sew(project, a, b, [interval(a.edges[2], .89, .08)], [interval(b.edges[2], .05, .81)])
        qyapi.sewings.mirror(0)
        for p, parts in ((None, 0), (a, 3), (b, 4)):
            if p:
                divide_edges(p, [2], parts=parts)
            original, mirrored = material_pairs(project)
            for x, y in zip(original, mirrored):
                same(x * [-1, 1] + [280, 0], y)

    def test_mirrored_mixed_runs(self):
        # These inputs exposed both a near-zero sliver and an asymmetric
        # decision at the linker's one-step threshold. Units are 6 mm.
        project = fresh()
        a, b = panels(project, points=[(-100, 0), (100, 0), (100, 360), (-100, 360)])
        for p in (a, b):
            qyapi.patterns.symmetry(p.name, "Y", "RIGHT")

        def intervals(p, steps):
            return [interval(p.edges[2], u / 60, v / 60) for u, v in steps]

        cases = [
            ([(10, 13), (16, 20), (24, 23), (7, 0), (26, 37)], [(9, 10), (8, 1), (30, 12)]),
            ([(17, 18), (19, 45), (1, 4), (6, 16)], [(22, 14), (23, 47), (2, 7), (13, 10)]),
        ]
        for first, second in cases:
            sew(project, a, b, intervals(a, first), intervals(b, second))
            # Inspect the topology before asking the mesh for any samples.
            mirrored_seam(project.sewings[0])
            self.assertGreater(min(s.absolute_length() for p in (a, b) for s in p.pieces_of(None)), .01)
            original, mirrored = material_pairs(project)
            for p, q in zip(original, mirrored):
                same(p * [-1, 1], q)
            project.remove_sewing(1)
            project.remove_sewing(0)


def sweep():
    """Compare directed cuts and material points without triangulating every case."""
    project = fresh()
    a, b = panels(project, points=[(-100, 0), (100, 0), (100, 360), (-100, 360)])
    for p in (a, b):
        qyapi.patterns.symmetry(p.name, "Y", "RIGHT")
    seam = sew(project, a, b, [interval(a.edges[2])], [interval(b.edges[2])])
    mirrored_seam(seam)

    def runs(rng, total):
        # One unit is 6 mm. Random gaps separate the runs even after a shuffle.
        cuts = sorted(rng.sample(range(1, total), rng.randint(1, 5) - 1))
        start = rng.randint(0, 3)
        spans = []
        for size in np.diff([0, *cuts, total]):
            end = start + int(size)
            spans.append((start, end) if rng.randint(0, 1) else (end, start))
            start = end + rng.randint(1, 3)
        rng.shuffle(spans)
        return spans

    for seed, gathered in ((1101, False), (343, True)):
        rng = random.Random(seed)
        for case in range(350):
            total = rng.randint(16, 40)
            inputs = (runs(rng, total), runs(rng, rng.randint(16, 40) if gathered else total))
            # Set both sides from the same independent data, preserving RNA
            # precision. The smaller fixture above exercises the UI's mirror action.
            for mirrored, seam in enumerate(project.sewings):
                for side, p, spans in zip(seam.sides, (a, b), inputs):
                    side.clear_spans()
                    edge = p.edges[5 if mirrored else 2]
                    for u, v in spans:
                        x, y = float(np.float32(u / 60)), float(np.float32(v / 60))
                        if mirrored:
                            x, y = 1 - x, 1 - y
                        side.add_span(edge, x, edge, y, x > y)
            try:
                project.calc_all_sewings_sections()
                if min(s.absolute_length() for p in (a, b) for s in p.pieces_of(None)) < .01:
                    raise AssertionError("unexpected sliver")
                original, reflected = project.sewings
                for left, right in zip(original.sides, reflected.sides):
                    grid = [[s.seg for s, *_ in side_sections(side)] for side in (left, right)]
                    if grid[0] != grid[1]:
                        raise AssertionError(f"segment counts differ: {grid}")
                first, second = [s.get_stitch_data()["stitches"] for s in project.sewings]
                for j, p in enumerate((a, b)):
                    xy = p.mesh_edge_points
                    same(xy[first[:, j]] * [-1, 1], xy[second[:, j]])
            except Exception as error:
                raise AssertionError(f"Seed {seed}, case {case}, runs {inputs}") from error
        print(f"[sewing] seed {seed}: 350 matching grids and stitch sequences", flush=True)


if __name__ == "__main__":
    Qianyi.register()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SewingPairs)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if "--sweep" in sys.argv:
        sweep()
