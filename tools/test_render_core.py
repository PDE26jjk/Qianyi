"""CPU-only regression tests for the frontend-neutral render plan."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace

import numpy as np

from Qianyi.render_core import (
    DocumentSnapshot,
    DisplayState,
    LayerKind,
    PatternSnapshot,
    PlanBuilder,
    PointSnapshot,
    SelectionState,
    SewingSideSnapshot,
    SewingSnapshot,
    build_plan,
    decode_pick_colors,
    encode_pick_ids,
    plan_from_json,
    plan_to_json,
)


def make_snapshot(mode="EDGE", sub_mode="", revision=1, selection=None,
                  invalid=False):
    outline = np.asarray(((0, 0), (10, 0), (10, 10), (0, 10)), dtype=np.float32)
    internal = np.asarray(((2, 2), (8, 8)), dtype=np.float32)
    pattern = PatternSnapshot(
        uuid=11,
        transform=((1, 0, 5), (0, 1, 7)),
        line_points=np.concatenate((outline, internal), axis=0),
        line_offsets=(0, 4, 6),
        line_uuids=(101, 102),
        line_closed=(True, False),
        line_internal=(False, True),
        vertex_points=((0, 0), (10, 0)),
        vertex_uuids=(201, 202),
        spline_points=((5, 0),),
        spline_uuids=(301,),
        spline_edge_uuids=(101,),
        handle_points=((3, 0),),
        handle_uuids=(401,),
        handle_edge_uuids=(101,),
        handle_slots=(1,),
        handle_line_points=((0, 0), (3, 0)),
        fill_positions=((0, 0), (10, 0), (10, 10), (0, 10)),
        fill_indices=((0, 1, 2), (0, 2, 3)),
        invalid=invalid,
        invalid_marker=(5, 5) if invalid else None,
    )
    sewing = SewingSnapshot(
        uuid=501,
        side1=SewingSideSnapshot(
            pattern_uuid=11,
            uuid=601,
            points=((1, 1), (9, 1)),
            offsets=(0, 2),
            end_points=(PointSnapshot((1, 1), 6011, "sewing_start", 11),),
            pointed=True,
        ),
        side2=SewingSideSnapshot(
            pattern_uuid=11,
            uuid=602,
            points=((1, 9), (9, 9)),
            offsets=(0, 2),
            end_points=(PointSnapshot((1, 9), 6021, "sewing_end", 11),),
        ),
        connector_side1=((1, 1),),
        connector_side2=((1, 9),),
        selected=True,
        color=(0.3, 0.3, 1.0, 1.0),
    )
    return DocumentSnapshot(
        document_id="fixture",
        revision=revision,
        patterns=(pattern,),
        sewings=(sewing,),
        edit_mode=mode,
        edit_sub_mode=sub_mode,
        selection=selection or SelectionState(),
    )


def make_wide_snapshot(edge_count=300):
    """One pattern with many edges, enough ids to pass the background value."""
    points, offsets, uuids = [], [0], []
    for index in range(edge_count):
        points.append((index, 0.0))
        points.append((index + 1, 0.0))
        offsets.append(len(points))
        uuids.append(1000 + index)
    pattern = PatternSnapshot(
        uuid=11,
        transform=((1, 0, 0), (0, 1, 0)),
        line_points=np.asarray(points, dtype=np.float32),
        line_offsets=tuple(offsets),
        line_uuids=tuple(uuids),
        line_closed=(False,) * edge_count,
        line_internal=(False,) * edge_count,
    )
    return DocumentSnapshot(document_id="wide", revision=1, patterns=(pattern,),
                            edit_mode="EDGE")


def layer(plan, name):
    return next((item for item in plan.layers if item.name == name), None)


def pick_layer(plan, name):
    return next((item for item in plan.pick.layers if item.name == name), None)


class RenderCoreTests(unittest.TestCase):
    def test_pick_color_round_trip_preserves_signed_ids(self):
        values = np.asarray((-1, 0, 1, 255, 0x7FFFFFFF, -0x80000000), dtype=np.int32)
        np.testing.assert_array_equal(decode_pick_colors(encode_pick_ids(values)), values)

    def test_transform_and_disjoint_path_indices(self):
        plan = build_plan(make_snapshot())
        outline = layer(plan, "outline")
        np.testing.assert_allclose(outline.positions,
                                   ((5, 7), (15, 7), (15, 17), (5, 17), (7, 9), (13, 15)))
        segments = {tuple(int(value) for value in row) for row in outline.indices}
        self.assertEqual(segments, {(0, 1), (1, 2), (2, 3), (3, 0), (4, 5)})

    def test_points_are_drawn_in_edge_mode_only(self):
        edge = build_plan(make_snapshot(mode="EDGE"))
        self.assertIsNotNone(layer(edge, "vertex"))
        self.assertIsNotNone(layer(edge, "spline_point"))
        for mode in ("PATTERN", "SEWING"):
            plan = build_plan(make_snapshot(mode=mode))
            self.assertIsNone(layer(plan, "vertex"), mode)
            self.assertIsNone(layer(plan, "spline_point"), mode)

    def test_sewing_is_drawn_in_sewing_mode_only(self):
        sewing = build_plan(make_snapshot(mode="SEWING"))
        self.assertIsNotNone(layer(sewing, "sewing"))
        self.assertIsNotNone(layer(sewing, "sewing_connector"))
        for mode in ("PATTERN", "EDGE"):
            plan = build_plan(make_snapshot(mode=mode))
            self.assertIsNone(layer(plan, "sewing"), mode)
            self.assertIsNone(layer(plan, "sewing_connector"), mode)

    def test_an_invalid_outline_is_red_and_its_internal_lines_are_not(self):
        plan = build_plan(make_snapshot(invalid=True))
        outline = layer(plan, "outline")
        np.testing.assert_allclose(outline.colors[:4], ((1.0, 0.25, 0.2, 1.0),) * 4)
        np.testing.assert_allclose(outline.colors[4:], ((0.2, 0.2, 0.8, 0.8),) * 2)
        marker = layer(plan, "invalid")
        self.assertIsNotNone(marker)
        self.assertEqual(marker.line_width, 3.0)
        # Two separate segments, never a polyline through the four points.
        self.assertEqual(marker.indices.shape[0], 2)

    def test_a_selected_edge_draws_its_handles_and_its_points(self):
        selection = SelectionState(edge_uuids=(101,), point_uuids=(202, 401, 301),
                                   handle_edge_uuids=(101,))
        plan = build_plan(make_snapshot(selection=selection))
        self.assertIsNotNone(layer(plan, "selected_edge"))
        handle_line = layer(plan, "handle_line")
        self.assertEqual(handle_line.line_width, 2.0)
        handle_point = layer(plan, "handle_point")
        self.assertEqual(handle_point.point_size, 4.0)
        self.assertEqual(handle_point.positions.shape[0], 1)
        selected = layer(plan, "selected_vertex")
        # A vertex, a spline point and a handle are all points of the outline.
        self.assertEqual(selected.positions.shape[0], 3)
        self.assertEqual(selected.point_size, 10.0)

    def test_nothing_selected_draws_no_selection_layers(self):
        plan = build_plan(make_snapshot())
        for name in ("selected_edge", "handle_line", "handle_point", "selected_vertex"):
            self.assertIsNone(layer(plan, name), name)

    def test_pick_ids_are_logical_and_mode_specific(self):
        plan = build_plan(make_snapshot(mode="EDGE"))
        edge_layer = pick_layer(plan, "id_edge")
        entry = plan.pick.resolve(int(edge_layer.pick_ids[0]))
        self.assertEqual((entry.pattern_uuid, entry.kind, entry.element_uuid),
                         (11, "edge", 101))
        point_layer = pick_layer(plan, "id_point")
        self.assertEqual(point_layer.order, 30)
        self.assertEqual(point_layer.point_size, 15.0)
        self.assertIsNone(pick_layer(plan, "id_handle"))

        sewing_plan = build_plan(make_snapshot(mode="SEWING"))
        self.assertEqual(sewing_plan.pick.resolve(
            int(pick_layer(sewing_plan, "id_sewing").pick_ids[0])).kind, "sewing_side")
        self.assertEqual(sewing_plan.pick.resolve(
            int(pick_layer(sewing_plan, "id_sewing_point").pick_ids[0])).kind,
            "sewing_start")

    def test_a_handle_is_pickable_when_its_edge_or_its_points_are(self):
        for selection in (SelectionState(edge_uuids=(101,)),
                          SelectionState(point_uuids=(401,)),
                          SelectionState(point_uuids=(301,))):
            plan = build_plan(make_snapshot(selection=selection))
            handle_layer = pick_layer(plan, "id_handle")
            self.assertIsNotNone(handle_layer, selection)
            self.assertEqual(handle_layer.point_size, 20.0)
            self.assertEqual(plan.pick.resolve(int(handle_layer.pick_ids[0])).kind,
                             "handle1")

    def test_no_pick_id_takes_the_background_value(self):
        plan = build_plan(make_wide_snapshot())
        edge_layer = pick_layer(plan, "id_edge")
        self.assertNotIn(255, {int(value) for value in edge_layer.pick_ids})
        self.assertIsNone(plan.pick.resolve(255))

    def test_a_pattern_is_pickable_in_every_display_mode(self):
        for mode in ("SOLID", "MESH", "STRESS", "DEBUG"):
            plan = build_plan(replace(make_snapshot(mode="PATTERN"),
                                      display=DisplayState(display_mode=mode)))
            self.assertIsNotNone(pick_layer(plan, "id_pattern_fill"), mode)
        mesh = build_plan(replace(make_snapshot(mode="PATTERN"),
                                  display=DisplayState(display_mode="MESH")))
        self.assertIsNone(layer(mesh, "pattern_fill"))

    def test_connectors_follow_each_side_of_the_seam(self):
        plan = build_plan(make_snapshot(mode="SEWING"))
        connector = layer(plan, "sewing_connector")
        # Both halves go through the pattern's transform, so a pattern that
        # moves takes its half of every connector with it.
        np.testing.assert_allclose(connector.positions, ((6, 8), (6, 16)))

    def test_dynamic_pick_entries_do_not_outlive_the_selection(self):
        builder = PlanBuilder()
        first = builder.build(make_snapshot(
            selection=SelectionState(edge_uuids=(101,), handle_edge_uuids=(101,))))
        second = builder.build(make_snapshot(revision=2))
        self.assertEqual(second.pick.entries, build_plan(make_snapshot()).pick.entries)
        self.assertGreater(len(first.pick.entries), len(second.pick.entries))

    def test_pattern_mode_picks_the_field_by_the_pattern_uuid(self):
        plan = build_plan(make_snapshot(mode="PATTERN"))
        fill = pick_layer(plan, "id_pattern_fill")
        self.assertTrue(np.all(fill.pick_ids == 11))
        # No entry stands for a pattern: the editor resolves that id itself.
        self.assertEqual(plan.pick.entries, (None,))

    def test_sewing_submode_uses_edge_pick_layers(self):
        plan = build_plan(make_snapshot(mode="SEWING", sub_mode="ADD_SEWING1"))
        self.assertIsNotNone(pick_layer(plan, "id_edge"))
        caps = pick_layer(plan, "id_sewing_caps")
        edges = pick_layer(plan, "id_edge")
        self.assertLess(caps.order, edges.order)
        self.assertEqual(set(caps.pick_ids), set(edges.pick_ids))
        self.assertEqual(plan.pick.resolve(int(caps.pick_ids[0])).kind, "edge")
        self.assertIsNone(pick_layer(build_plan(make_snapshot(mode="EDGE")), "id_sewing_caps"))
        self.assertIsNone(pick_layer(plan, "id_sewing"))

    def test_plan_cache_and_debug_rebuild(self):
        snapshot = make_snapshot()
        builder = PlanBuilder()
        first = builder.build(snapshot)
        self.assertIs(first, builder.build(snapshot))
        second = builder.build(make_snapshot(revision=2))
        self.assertIsNot(second, first)
        debug = PlanBuilder(debug_rebuild=True)
        debug_first = debug.build(snapshot)
        debug_second = debug.build(snapshot)
        self.assertIsNot(debug_first, debug_second)
        self.assertEqual([item.name for item in debug_first.layers],
                         [item.name for item in debug_second.layers])
        # A cached plan and a full rebuild of the same snapshot are the same
        # plan, layer for layer.
        full = build_plan(snapshot)
        self.assertEqual([item.name for item in full.layers],
                         [item.name for item in first.layers])
        for cached_layer, full_layer in zip(first.layers, full.layers):
            np.testing.assert_array_equal(cached_layer.positions,
                                          full_layer.positions)
            np.testing.assert_array_equal(cached_layer.colors, full_layer.colors)
        self.assertEqual(first.pick.entries, full.pick.entries)

    def test_a_selection_change_keeps_the_layers_it_does_not_touch(self):
        builder = PlanBuilder()
        idle = builder.build(make_snapshot())
        chosen = builder.build(make_snapshot(
            revision=2, selection=SelectionState(edge_uuids=(101,),
                                                 handle_edge_uuids=(101,))))
        self.assertIs(layer(idle, "outline"), layer(chosen, "outline"))
        self.assertIs(layer(idle, "vertex"), layer(chosen, "vertex"))
        self.assertIsNotNone(layer(chosen, "selected_edge"))

    def test_layer_order_is_canonical_and_shared_by_visible_and_pick_plans(self):
        plan = build_plan(make_snapshot(mode="EDGE"))
        self.assertEqual([item.order for item in plan.layers],
                         sorted(item.order for item in plan.layers))
        self.assertEqual([item.order for item in plan.pick.layers],
                         sorted(item.order for item in plan.pick.layers))

    def test_flat_fill_is_grouped_and_mesh_mode_omits_it(self):
        solid = build_plan(make_snapshot(mode="EDGE"))
        fill = layer(solid, "pattern_fill")
        self.assertEqual(fill.primitive.value, "TRIS")
        self.assertEqual(fill.indices.shape[1], 3)
        mesh = build_plan(replace(make_snapshot(mode="EDGE"),
                                  display=DisplayState(display_mode="MESH")))
        self.assertIsNone(layer(mesh, "pattern_fill"))

    def test_visible_colors_match_the_editor_constants(self):
        plan = build_plan(make_snapshot(mode="EDGE"))
        outline = layer(plan, "outline")
        self.assertEqual(tuple(outline.colors[0]), (0.2, 0.2, 0.8, 0.8))
        self.assertEqual(tuple(layer(plan, "vertex").colors[0]), (0.6, 0.6, 0.2, 1.0))
        self.assertEqual(tuple(layer(plan, "spline_point").colors[0]),
                         (1.0, 0.2, 0.0, 0.8))

    def test_plan_round_trip_contains_only_neutral_values(self):
        plan = build_plan(make_snapshot())
        encoded = plan_to_json(plan)
        decoded = json.loads(encoded)
        round_trip = plan_from_json(encoded)
        self.assertEqual(decoded["document_id"], "fixture")
        self.assertNotIn("bpy", encoded)
        self.assertNotIn("gpu", encoded)
        self.assertEqual(round_trip.pick.entries, plan.pick.entries)
        for before, after in zip(plan.layers, round_trip.layers):
            np.testing.assert_array_equal(before.positions, after.positions)
            np.testing.assert_array_equal(before.indices, after.indices)


if __name__ == "__main__":
    unittest.main()
