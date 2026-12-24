"""NumPy reference builder for the frontend-neutral render plan.

Two things make a click cheap here. Everything is filtered with array masks
rather than one Python object per element, and the layers that do not depend
on the selection are built once and handed back as the same objects, so a
frontend that caches a GPU batch per layer keeps it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

import numpy as np

from .protocol import (
    BlendMode,
    DocumentSnapshot,
    LayerKind,
    PatternSnapshot,
    PathSnapshot,
    PickEntry,
    PickPlan,
    Primitive,
    RenderLayer,
    RenderPlan,
    SelectionState,
)


def apply_affine(points, transform) -> np.ndarray:
    """Apply a 2x3 affine transform to an (N, 2) array."""
    values = np.asarray(points, dtype=np.float32).reshape((-1, 2))
    matrix = np.asarray(transform, dtype=np.float32).reshape((2, 3))
    result = values @ matrix[:, :2].T + matrix[:, 2]
    return np.ascontiguousarray(result, dtype=np.float32)


def _segments(offsets, closed=None) -> np.ndarray:
    """Index pairs for concatenated paths, without crossing a path boundary."""
    offsets = np.asarray(offsets, dtype=np.int32)
    if offsets.size < 2:
        return np.zeros((0, 2), dtype=np.int32)
    total = int(offsets[-1])
    if total < 2:
        return np.zeros((0, 2), dtype=np.int32)
    starts = np.arange(total - 1, dtype=np.int32)
    ends = starts + 1
    if offsets.size > 2:
        boundary = np.zeros(total, dtype=np.bool_)
        boundary[offsets[1:-1]] = True
        keep = ~boundary[ends]
        starts = starts[keep]
        ends = ends[keep]
    pairs = [np.column_stack((starts, ends))]
    if closed is not None:
        closed = np.asarray(closed, dtype=np.bool_)
        index = np.nonzero(closed)[0]
        if index.size:
            first = offsets[index]
            last = offsets[index + 1] - 1
            valid = last > first
            if valid.any():
                pairs.append(np.column_stack((last[valid], first[valid])))
    return np.ascontiguousarray(np.concatenate(pairs, axis=0), dtype=np.int32)


def _path_of_point(offsets) -> np.ndarray:
    """Which path each point of a concatenated column belongs to."""
    counts = np.diff(np.asarray(offsets, dtype=np.int32))
    return np.repeat(np.arange(counts.size, dtype=np.int32), counts)


def _concat(arrays, width: int) -> np.ndarray:
    kept = [array for array in arrays if array is not None and len(array)]
    if not kept:
        return np.zeros((0, width), dtype=np.float32)
    return np.ascontiguousarray(np.concatenate(kept, axis=0), dtype=np.float32)


def _concat_indices(arrays) -> np.ndarray:
    kept = [array for array in arrays if array is not None and len(array)]
    if not kept:
        return np.zeros((0, 2), dtype=np.int32)
    return np.ascontiguousarray(np.concatenate(kept, axis=0), dtype=np.int32)


def _concat_ids(arrays) -> np.ndarray:
    kept = [array for array in arrays if array is not None and len(array)]
    if not kept:
        return np.zeros((0,), dtype=np.int32)
    return np.ascontiguousarray(np.concatenate(kept, axis=0), dtype=np.int32)


def _shift(indices: np.ndarray, offset: int) -> np.ndarray:
    if not len(indices):
        return indices
    return indices + np.int32(offset)


def _compact(positions: np.ndarray, segments: np.ndarray):
    """Keep only the points a segment list uses, and reindex it."""
    if not len(segments):
        return np.zeros((0, 2), dtype=np.float32), np.zeros((0, 2), dtype=np.int32)
    used, inverse = np.unique(segments.reshape(-1), return_inverse=True)
    return (np.ascontiguousarray(positions[used], dtype=np.float32),
            np.ascontiguousarray(inverse.reshape(segments.shape), dtype=np.int32))


def _uniform(count: int, color) -> np.ndarray:
    return np.repeat(np.asarray(color, dtype=np.float32)[None, :], count, axis=0)


def _line_layer(name, kind, positions, indices, colors, order, width):
    if positions.shape[0] == 0 or indices.shape[0] == 0:
        return None
    return RenderLayer(name=name, kind=kind, primitive=Primitive.LINES,
                       positions=positions, indices=indices, colors=colors,
                       line_width=width, order=order)


def _point_layer(name, kind, positions, colors, order, size):
    if positions.shape[0] == 0:
        return None
    return RenderLayer(name=name, kind=kind, primitive=Primitive.POINTS,
                       positions=positions, colors=colors, point_size=size,
                       order=order)


def _pick_layer(name, kind, primitive, positions, indices, pick_ids, order,
                width=1.0, size=1.0):
    if positions.shape[0] == 0:
        return None
    if primitive == Primitive.LINES and (indices is None or indices.shape[0] == 0):
        return None
    return RenderLayer(name=name, kind=kind, primitive=primitive,
                       positions=positions, indices=indices, pick_ids=pick_ids,
                       line_width=width, point_size=size, blend=BlendMode.NONE,
                       order=order)


@dataclass(frozen=True)
class _Prepared:
    """One pattern's columns with its transform already applied."""

    key: tuple
    uuid: int
    transform: np.ndarray
    line_points: np.ndarray
    line_offsets: np.ndarray
    line_uuids: np.ndarray
    line_internal: np.ndarray
    line_path_of_point: np.ndarray
    line_segments: np.ndarray
    vertex_points: np.ndarray
    vertex_uuids: np.ndarray
    spline_points: np.ndarray
    spline_uuids: np.ndarray
    spline_edge_uuids: np.ndarray
    handle_points: np.ndarray
    handle_uuids: np.ndarray
    handle_edge_uuids: np.ndarray
    handle_slots: np.ndarray
    handle_line_points: np.ndarray
    fill_points: Optional[np.ndarray]
    fill_indices: Optional[np.ndarray]


def _prepare(pattern: PatternSnapshot, key: tuple) -> _Prepared:
    transform = np.asarray(pattern.transform, dtype=np.float32)
    fill_points = None
    if pattern.fill_positions is not None:
        fill_points = apply_affine(pattern.fill_positions, transform)
    return _Prepared(
        key=key,
        uuid=int(pattern.uuid),
        transform=transform,
        line_points=apply_affine(pattern.line_points, transform),
        line_offsets=np.asarray(pattern.line_offsets, dtype=np.int32),
        line_uuids=np.asarray(pattern.line_uuids, dtype=np.int32),
        line_internal=np.asarray(pattern.line_internal, dtype=np.bool_),
        line_path_of_point=_path_of_point(pattern.line_offsets),
        line_segments=_segments(pattern.line_offsets, pattern.line_closed),
        vertex_points=apply_affine(pattern.vertex_points, transform),
        vertex_uuids=np.asarray(pattern.vertex_uuids, dtype=np.int32),
        spline_points=apply_affine(pattern.spline_points, transform),
        spline_uuids=np.asarray(pattern.spline_uuids, dtype=np.int32),
        spline_edge_uuids=np.asarray(pattern.spline_edge_uuids, dtype=np.int32),
        handle_points=apply_affine(pattern.handle_points, transform),
        handle_uuids=np.asarray(pattern.handle_uuids, dtype=np.int32),
        handle_edge_uuids=np.asarray(pattern.handle_edge_uuids, dtype=np.int32),
        handle_slots=np.asarray(pattern.handle_slots, dtype=np.int32),
        handle_line_points=apply_affine(pattern.handle_line_points, transform),
        fill_points=fill_points,
        fill_indices=(None if pattern.fill_indices is None
                      else np.asarray(pattern.fill_indices, dtype=np.int32)),
    )


def _subset_paths(prep: _Prepared, path_mask: np.ndarray):
    """Positions and segments of the paths a per-path mask selects."""
    if not len(prep.line_segments):
        return np.zeros((0, 2), dtype=np.float32), np.zeros((0, 2), dtype=np.int32)
    point_mask = path_mask[prep.line_path_of_point]
    segments = prep.line_segments[point_mask[prep.line_segments[:, 0]]
                                   & point_mask[prep.line_segments[:, 1]]]
    return _compact(prep.line_points, segments)


# The id buffer is cleared to (0, 0, 0, 1), which decodes to 255, and a pick
# reads 255 as "nothing here". An element that drew itself with 255 could
# never be picked, so the table steps over that id and leaves the slot empty.
_RESERVED_PICK_IDS = (255,)


@dataclass
class _PickRegistry:
    """Logical pick targets, and the id each one is drawn with."""

    document_id: str
    entries: List[Optional[PickEntry]]
    ids: Dict[PickEntry, int]

    @classmethod
    def create(cls, document_id: str):
        return cls(document_id, [None], {})

    def register(self, pattern_uuid: int, kind: str, element_uuid: int) -> int:
        entry = PickEntry(self.document_id, int(pattern_uuid), kind,
                          int(element_uuid))
        pick_id = self.ids.get(entry)
        if pick_id is None:
            pick_id = len(self.entries)
            while pick_id in _RESERVED_PICK_IDS:
                self.entries.append(None)
                pick_id = len(self.entries)
            self.entries.append(entry)
            self.ids[entry] = pick_id
        return pick_id


class _DynamicPickIds:
    """Ids for the pick layers that follow the selection or the pointer.

    They start where the base table ends and are handed out afresh on every
    build, so a cached base table is never written to and a plan built from
    scratch answers with the same ids - which is what keeps a plan that was
    reused equivalent to one that was not.
    """

    def __init__(self, document_id: str, offset: int):
        self.document_id = document_id
        self.offset = int(offset)
        self.entries: List[Optional[PickEntry]] = []

    def register(self, pattern_uuid: int, kind: str, element_uuid: int) -> int:
        pick_id = self.offset + len(self.entries)
        while pick_id in _RESERVED_PICK_IDS:
            self.entries.append(None)
            pick_id = self.offset + len(self.entries)
        self.entries.append(PickEntry(self.document_id, int(pattern_uuid), kind,
                                      int(element_uuid)))
        return pick_id


def _invalid_marker_paths(pattern: PatternSnapshot, display):
    """The cross that marks where an outline crosses itself.

    Two separate segments, not one polyline: the editor draws the marker as a
    pair of lines, and a polyline through the four points would draw a
    diagonal across it as well.
    """
    if pattern.invalid_marker is None:
        return ()
    x, y = float(pattern.invalid_marker[0]), float(pattern.invalid_marker[1])
    size = 5.0
    return (PathSnapshot(points=((x - size, y), (x + size, y)),
                         pattern_uuid=int(pattern.uuid), element_uuid=-1,
                         kind="invalid", color=display.invalid_color),
            PathSnapshot(points=((x, y - size), (x, y + size)),
                         pattern_uuid=int(pattern.uuid), element_uuid=-1,
                         kind="invalid", color=display.invalid_color))


def _base_visible(snapshot: DocumentSnapshot, prepared: List[_Prepared]):
    """The layers that do not depend on what is selected."""
    display = snapshot.display
    layers = []
    patterns = snapshot.patterns

    if display.display_mode == "SOLID":
        fill_positions, fill_indices, fill_colors = [], [], []
        offset = 0
        for pattern, prep in zip(patterns, prepared):  # one optional fill per pattern
            if not pattern.draw or prep.fill_points is None or prep.fill_indices is None:
                continue
            fill_positions.append(prep.fill_points)
            fill_indices.append(prep.fill_indices + offset)
            fill_colors.append(_uniform(prep.fill_points.shape[0], pattern.fill_color))
            offset += prep.fill_points.shape[0]
        if fill_positions:
            layers.append(RenderLayer(
                name="pattern_fill", kind=LayerKind.PATTERN_FILL,
                primitive=Primitive.TRIS,
                positions=np.concatenate(fill_positions, axis=0),
                indices=np.concatenate(fill_indices, axis=0),
                colors=np.concatenate(fill_colors, axis=0), order=0))

    line_positions, line_indices, line_colors = [], [], []
    offset = 0
    for pattern, prep in zip(patterns, prepared):  # one colour group per pattern
        if not pattern.draw or not len(prep.line_points):
            continue
        # An outline that crosses itself is drawn in the invalid colour; the
        # internal lines of the same pattern keep the normal one.
        outline_color = display.invalid_color if pattern.invalid else display.line_color
        per_path = np.where(prep.line_internal[:, None],
                            np.asarray(display.line_color, dtype=np.float32)[None, :],
                            np.asarray(outline_color, dtype=np.float32)[None, :])
        line_positions.append(prep.line_points)
        line_indices.append(_shift(prep.line_segments, offset))
        line_colors.append(per_path[prep.line_path_of_point])
        offset += prep.line_points.shape[0]
    layer = _line_layer("outline", LayerKind.OUTLINE, _concat(line_positions, 2),
                        _concat_indices(line_indices), _concat(line_colors, 4), 10, 1.0)
    if layer is not None:
        layers.append(layer)

    # Each kind of guide keeps the width it is drawn with, so they are separate
    # layers: the axis is a thin line, the crossing marker a thick cross.
    for kind_name, order, width in (("symmetry", 20, 1.0), ("invalid", 21, 3.0),
                                    ("grain", 22, 2.0)):
        positions, indices, colors = [], [], []
        offset = 0
        for pattern, prep in zip(patterns, prepared):  # a pattern has a few guides
            if not pattern.draw:
                continue
            paths = [path for path in pattern.guide_paths if path.kind == kind_name]
            if kind_name == "invalid":
                paths.extend(_invalid_marker_paths(pattern, display))
            for path in paths:
                points = apply_affine(path.points, prep.transform)
                segments = _segments(np.asarray((0, len(points)), dtype=np.int32))
                positions.append(points)
                indices.append(_shift(segments, offset))
                colors.append(_uniform(len(points), path.color or display.line_color))
                offset += len(points)
        layer = _line_layer(kind_name, LayerKind.GUIDE, _concat(positions, 2),
                            _concat_indices(indices), _concat(colors, 4), order, width)
        if layer is not None:
            layers.append(layer)

    if snapshot.edit_mode == "EDGE":
        drawn = [prep for pattern, prep in zip(patterns, prepared) if pattern.draw]
        positions = _concat([prep.vertex_points for prep in drawn], 2)
        layer = _point_layer("vertex", LayerKind.VERTEX, positions,
                             _uniform(positions.shape[0], display.point_color), 40, 8.0)
        if layer is not None:
            layers.append(layer)
        positions = _concat([prep.spline_points for prep in drawn], 2)
        layer = _point_layer("spline_point", LayerKind.SPLINE_POINT, positions,
                             _uniform(positions.shape[0], display.spline_color), 41, 5.0)
        if layer is not None:
            layers.append(layer)

    if snapshot.edit_mode == "SEWING":
        by_uuid = {prep.uuid: prep for prep in prepared}
        positions, indices, colors = [], [], []
        offset = 0
        for sewing in snapshot.sewings:  # one side pair per sewing record
            for side in (sewing.side1, sewing.side2):
                prep = by_uuid.get(int(side.pattern_uuid))
                if prep is None or not len(side.points):
                    continue
                points = apply_affine(side.points, prep.transform)
                positions.append(points)
                indices.append(_shift(_segments(side.offsets), offset))
                colors.append(_uniform(len(points), sewing.color))
                offset += len(points)
        layer = _line_layer("sewing", LayerKind.SEWING, _concat(positions, 2),
                            _concat_indices(indices), _concat(colors, 4), 60, 5.0)
        if layer is not None:
            layers.append(layer)

    return tuple(layers)


def _selection_visible(snapshot: DocumentSnapshot, prepared: List[_Prepared]):
    """The layers that follow the selection, rebuilt whenever it changes."""
    display = snapshot.display
    selection = snapshot.selection
    layers = []

    if snapshot.edit_mode == "PATTERN":
        positions, indices, colors = [], [], []
        offset = 0
        for pattern, prep in zip(snapshot.patterns, prepared):  # one outline per pattern
            if not pattern.selected or not pattern.draw:
                continue
            points, segments = _subset_paths(prep, ~prep.line_internal)
            if not len(points):
                continue
            positions.append(points)
            indices.append(_shift(segments, offset))
            colors.append(_uniform(len(points), display.selected_line_color))
            offset += len(points)
        layer = _line_layer("selected_pattern", LayerKind.SELECTED_OUTLINE,
                            _concat(positions, 2), _concat_indices(indices),
                            _concat(colors, 4), 31, 3.0)
        if layer is not None:
            layers.append(layer)

    if snapshot.edit_mode == "EDGE":
        drawn = [prep for pattern, prep in zip(snapshot.patterns, prepared)
                 if pattern.draw]
        edge_uuids = np.asarray(selection.edge_uuids, dtype=np.int32)
        handle_edge_uuids = np.asarray(selection.handle_edge_uuids, dtype=np.int32)
        point_uuids = np.asarray(selection.point_uuids, dtype=np.int32)

        positions, indices, colors = [], [], []
        offset = 0
        for prep in drawn:  # one pattern's share of the selection
            if not len(edge_uuids):
                break
            points, segments = _subset_paths(prep, np.isin(prep.line_uuids, edge_uuids))
            if not len(points):
                continue
            positions.append(points)
            indices.append(_shift(segments, offset))
            colors.append(_uniform(len(points), display.selected_edge_color))
            offset += len(points)
        layer = _line_layer("selected_edge", LayerKind.SELECTED_EDGE,
                            _concat(positions, 2), _concat_indices(indices),
                            _concat(colors, 4), 45, 3.0)
        if layer is not None:
            layers.append(layer)

        line_positions, line_colors = [], []
        point_positions, point_colors = [], []
        for prep in drawn:  # one pattern's handles per selected edge
            if not len(handle_edge_uuids) or not len(prep.handle_uuids):
                continue
            mask = np.isin(prep.handle_edge_uuids, handle_edge_uuids)
            if not mask.any():
                continue
            pairs = prep.handle_line_points[np.repeat(mask, 2)]
            if len(pairs):
                line_positions.append(pairs)
                line_colors.append(_uniform(len(pairs), display.handle_line_color))
            points = prep.handle_points[mask]
            point_positions.append(points)
            point_colors.append(_uniform(len(points), display.handle_point_color))
        if line_positions:
            points = np.concatenate(line_positions, axis=0)
            layers.append(RenderLayer(
                name="handle_line", kind=LayerKind.SELECTED_HANDLE_LINE,
                primitive=Primitive.LINES, positions=points,
                indices=np.arange(len(points), dtype=np.int32).reshape(-1, 2),
                colors=np.concatenate(line_colors, axis=0),
                line_width=2.0, order=49))
        layer = _point_layer("handle_point", LayerKind.SELECTED_HANDLE,
                             _concat(point_positions, 2),
                             _concat(point_colors, 4), 50, 4.0)
        if layer is not None:
            layers.append(layer)

        # A selected point is drawn wherever it sits: a vertex, a spline point
        # and a handle are all points of the outline to the editor.
        positions, colors = [], []
        for prep in drawn:  # one pattern's share of the selection
            for points_column, uuids_column in (
                    (prep.vertex_points, prep.vertex_uuids),
                    (prep.spline_points, prep.spline_uuids),
                    (prep.handle_points, prep.handle_uuids)):
                if not len(point_uuids) or not len(uuids_column):
                    continue
                mask = np.isin(uuids_column, point_uuids)
                if not mask.any():
                    continue
                points = points_column[mask]
                positions.append(points)
                colors.append(_uniform(len(points), display.selected_point_color))
        layer = _point_layer("selected_vertex", LayerKind.SELECTED_VERTEX,
                             _concat(positions, 2), _concat(colors, 4), 51, 10.0)
        if layer is not None:
            layers.append(layer)

    if snapshot.edit_mode == "SEWING":
        by_uuid = {prep.uuid: prep for prep in prepared}
        positions, colors = [], []
        for sewing in snapshot.sewings:  # only a selected seam shows its connectors
            first = sewing.connector_side1
            second = sewing.connector_side2
            if not sewing.selected or first is None or second is None:
                continue
            prep1 = by_uuid.get(int(sewing.side1.pattern_uuid))
            prep2 = by_uuid.get(int(sewing.side2.pattern_uuid))
            if prep1 is None or prep2 is None or not len(first):
                continue
            # Each half goes through its own side's transform, so a pattern
            # that moved takes its half of every connector with it.
            points = np.empty((len(first) * 2, 2), dtype=np.float32)
            points[0::2] = apply_affine(first, prep1.transform)
            points[1::2] = apply_affine(second, prep2.transform)
            positions.append(points)
            colors.append(_uniform(len(points), sewing.color))
        if positions:
            points = np.concatenate(positions, axis=0)
            layers.append(RenderLayer(
                name="sewing_connector", kind=LayerKind.SEWING_CONNECTOR,
                primitive=Primitive.LINES, positions=points,
                indices=np.arange(len(points), dtype=np.int32).reshape(-1, 2),
                colors=np.concatenate(colors, axis=0),
                line_width=1.0, order=61))

    return tuple(layers)


def _base_pick(snapshot: DocumentSnapshot, prepared: List[_Prepared],
               registry: _PickRegistry):
    """The pick layers that do not depend on the selection or the pointer."""
    layers = []
    mode = snapshot.edit_mode
    if mode == "PATTERN":
        # The pattern field is picked by the pattern's own uuid, the way the
        # editor's own pass drew it: a pick that reads it back resolves through
        # the identity map, and no pick entry stands for it.
        fill_positions, fill_indices, pick_ids = [], [], []
        offset = 0
        for pattern, prep in zip(snapshot.patterns, prepared):
            if not pattern.draw or prep.fill_points is None or prep.fill_indices is None:
                continue
            fill_positions.append(prep.fill_points)
            fill_indices.append(prep.fill_indices + offset)
            pick_ids.append(np.full(prep.fill_points.shape[0], int(pattern.uuid),
                                    dtype=np.int32))
            offset += prep.fill_points.shape[0]
        if fill_positions:
            layer = _pick_layer("id_pattern_fill", LayerKind.ID_PATTERN_FILL,
                                Primitive.TRIS, np.concatenate(fill_positions, axis=0),
                                np.concatenate(fill_indices, axis=0),
                                np.concatenate(pick_ids, axis=0), 10)
            if layer is not None:
                layers.append(layer)
        return tuple(layers)

    if mode == "EDGE" or (mode == "SEWING" and snapshot.edit_sub_mode == "ADD_SEWING1"):
        drawn = [prep for pattern, prep in zip(snapshot.patterns, prepared)
                 if pattern.draw]
        positions, indices, pick_ids = [], [], []
        offset = 0
        caps, cap_ids = [], []
        for prep in drawn:  # one edge id per path and pattern
            if not len(prep.line_points):
                continue
            path_ids = np.empty(prep.line_uuids.shape[0], dtype=np.int32)
            for index, edge_uuid in enumerate(prep.line_uuids):
                # loop: one logical id per drawn path, which is what a pick reads
                path_ids[index] = registry.register(prep.uuid, "edge", int(edge_uuid))
            positions.append(prep.line_points)
            indices.append(_shift(prep.line_segments, offset))
            pick_ids.append(path_ids[prep.line_path_of_point])
            if mode == "SEWING":
                # Butt caps can miss the exact corner after view-to-pixel rounding.
                valid = np.diff(prep.line_offsets) >= 2
                ends = np.column_stack((prep.line_offsets[:-1], prep.line_offsets[1:] - 1))[valid]
                caps.append(prep.line_points[ends.ravel()])
                cap_ids.append(np.repeat(path_ids[valid], 2))
            offset += prep.line_points.shape[0]
        if caps:
            # Draw before edges so the fallback never replaces a valid segment hit.
            cap = _pick_layer("id_sewing_caps", LayerKind.ID_EDGE, Primitive.POINTS,
                              _concat(caps, 2), None, _concat_ids(cap_ids), 9, size=3.0)
            if cap is not None:
                layers.append(cap)
        layer = _pick_layer("id_edge", LayerKind.ID_EDGE, Primitive.LINES,
                            _concat(positions, 2), _concat_indices(indices),
                            _concat_ids(pick_ids), 10, width=10.0)
        if layer is not None:
            layers.append(layer)
        if mode == "EDGE":
            positions, pick_ids = [], []
            for prep in drawn:  # the points of one pattern share its transform
                if len(prep.spline_points):
                    positions.append(prep.spline_points)
                    pick_ids.append(np.asarray(
                        [registry.register(prep.uuid, "spline_point", int(value))
                         for value in prep.spline_uuids], dtype=np.int32))
                if len(prep.vertex_points):
                    positions.append(prep.vertex_points)
                    pick_ids.append(np.asarray(
                        [registry.register(prep.uuid, "vertex", int(value))
                         for value in prep.vertex_uuids], dtype=np.int32))
            layer = _pick_layer("id_point", LayerKind.ID_POINT, Primitive.POINTS,
                                _concat(positions, 2), None, _concat_ids(pick_ids),
                                30, size=15.0)
            if layer is not None:
                layers.append(layer)
        return tuple(layers)

    if mode == "SEWING":
        by_uuid = {prep.uuid: prep for prep in prepared}
        positions, indices, pick_ids = [], [], []
        offset = 0
        for sewing in snapshot.sewings:  # one side pair per sewing record
            for side in (sewing.side1, sewing.side2):
                prep = by_uuid.get(int(side.pattern_uuid))
                if prep is None or not len(side.points):
                    continue
                pick_id = registry.register(int(side.pattern_uuid), "sewing_side",
                                            int(side.uuid))
                points = apply_affine(side.points, prep.transform)
                positions.append(points)
                indices.append(_shift(_segments(side.offsets), offset))
                pick_ids.append(np.full(len(points), pick_id, dtype=np.int32))
                offset += len(points)
        layer = _pick_layer("id_sewing", LayerKind.ID_SEWING, Primitive.LINES,
                            _concat(positions, 2), _concat_indices(indices),
                            _concat_ids(pick_ids), 10, width=10.0)
        if layer is not None:
            layers.append(layer)
    return tuple(layers)


def _pickable_handles(prep: _Prepared, selection: SelectionState) -> np.ndarray:
    """The handles the pick pass draws: an edge that is selected, or whose own
    points are."""
    if not len(prep.handle_uuids):
        return np.zeros((0,), dtype=np.bool_)
    edge_uuids = np.asarray(selection.edge_uuids, dtype=np.int32)
    point_uuids = np.asarray(selection.point_uuids, dtype=np.int32)
    edges_with_point = np.concatenate((
        prep.handle_edge_uuids[np.isin(prep.handle_uuids, point_uuids)],
        prep.spline_edge_uuids[np.isin(prep.spline_uuids, point_uuids)]))
    return (np.isin(prep.handle_edge_uuids, edge_uuids)
            | np.isin(prep.handle_edge_uuids, edges_with_point))


def _dynamic_pick(snapshot: DocumentSnapshot, prepared: List[_Prepared],
                  registry):
    """The pick layers that follow the selection or the half under the pointer."""
    layers = []
    if snapshot.edit_mode == "EDGE":
        drawn = [prep for pattern, prep in zip(snapshot.patterns, prepared)
                 if pattern.draw]
        positions, pick_ids = [], []
        for prep in drawn:  # one pattern's pickable handles
            mask = _pickable_handles(prep, snapshot.selection)
            if not mask.any():
                continue
            points = prep.handle_points[mask]
            positions.append(points)
            # loop: one logical id per drawn handle, which is what a pick reads
            pick_ids.append(np.asarray(
                [registry.register(prep.uuid, f"handle{int(slot)}", int(value))
                 for value, slot in zip(prep.handle_uuids[mask],
                                        prep.handle_slots[mask])],
                dtype=np.int32))
        layer = _pick_layer("id_handle", LayerKind.ID_HANDLE, Primitive.POINTS,
                            _concat(positions, 2), None, _concat_ids(pick_ids),
                            20, size=20.0)
        if layer is not None:
            layers.append(layer)
        return tuple(layers)

    if snapshot.edit_mode == "SEWING" and snapshot.edit_sub_mode != "ADD_SEWING1":
        by_uuid = {prep.uuid: prep for prep in prepared}
        positions, pick_ids = [], []
        for sewing in snapshot.sewings:  # the ends of the half under the pointer
            for side in (sewing.side1, sewing.side2):
                if not side.pointed or not side.end_points:
                    continue
                prep = by_uuid.get(int(side.pattern_uuid))
                if prep is None:
                    continue
                for point in side.end_points:
                    # loop: one logical end per drawn run, which is what a pick reads
                    position = apply_affine(np.asarray((point.position,),
                                                        dtype=np.float32),
                                            prep.transform)
                    positions.append(position)
                    pick_ids.append(np.asarray(
                        [registry.register(int(side.pattern_uuid), point.kind,
                                           int(point.element_uuid))], dtype=np.int32))
        layer = _pick_layer("id_sewing_point", LayerKind.ID_SEWING_POINT,
                            Primitive.POINTS, _concat(positions, 2), None,
                            _concat_ids(pick_ids), 20, size=15.0)
        if layer is not None:
            layers.append(layer)
    return tuple(layers)


def build_plan(snapshot: DocumentSnapshot) -> RenderPlan:
    """Build the reference plan from one immutable neutral snapshot."""
    prepared = [_prepare(pattern, ()) for pattern in snapshot.patterns]
    registry = _PickRegistry.create(snapshot.document_id)
    base_pick = _base_pick(snapshot, prepared, registry)
    # The dynamic ids start where the base table ends, so they are only
    # handed out once the base table is complete.
    dynamic = _DynamicPickIds(snapshot.document_id, len(registry.entries))
    visible = _base_visible(snapshot, prepared) + _selection_visible(snapshot, prepared)
    pick = base_pick + _dynamic_pick(snapshot, prepared, dynamic)
    return RenderPlan(document_id=snapshot.document_id,
                      revision=int(snapshot.revision),
                      edit_mode=snapshot.edit_mode,
                      edit_sub_mode=snapshot.edit_sub_mode,
                      layers=tuple(sorted(visible, key=lambda item: item.order)),
                      pick=PickPlan(layers=tuple(sorted(pick, key=lambda item: item.order)),
                                    entries=tuple(registry.entries)
                                    + tuple(dynamic.entries)))


class PlanBuilder:
    """Cache what a frame does not have to rebuild, and reuse the objects."""

    def __init__(self, debug_rebuild: bool = False):
        self.debug_rebuild = bool(debug_rebuild)
        self._prepared: Dict[int, _Prepared] = {}
        self._base_cache_key = None
        self._base = None
        self._last_key = None
        self._last_plan: Optional[RenderPlan] = None
        self._static_cache: Dict[tuple, RenderPlan] = {}

    def clear(self):
        self._prepared.clear()
        self._base_cache_key = None
        self._base = None
        self._last_key = None
        self._last_plan = None
        self._static_cache.clear()

    def _prepare_all(self, snapshot: DocumentSnapshot) -> List[_Prepared]:
        prepared = []
        for pattern in snapshot.patterns:  # one cache entry per pattern
            uuid = int(pattern.uuid)
            key = (uuid, int(pattern.geometry_revision),
                   np.asarray(pattern.transform, dtype=np.float32).tobytes())
            cached = self._prepared.get(uuid)
            if cached is None or cached.key != key:
                cached = _prepare(pattern, key)
                self._prepared[uuid] = cached
            prepared.append(cached)
        return prepared

    @staticmethod
    def _base_key(snapshot: DocumentSnapshot, prepared: List[_Prepared]):
        return (snapshot.document_id, snapshot.edit_mode, snapshot.edit_sub_mode,
                snapshot.display,
                tuple(item.key for item in prepared),
                tuple((int(pattern.uuid), bool(pattern.invalid),
                       tuple(pattern.fill_color), pattern.invalid_marker)
                      for pattern in snapshot.patterns),
                tuple((int(sewing.uuid), int(sewing.geometry_revision),
                       tuple(sewing.color)) for sewing in snapshot.sewings))

    def build(self, snapshot: DocumentSnapshot, force: bool = False) -> RenderPlan:
        key = (snapshot.document_id, int(snapshot.revision), snapshot.edit_mode,
               snapshot.edit_sub_mode)
        if (not force and not self.debug_rebuild and self._last_key == key
                and self._last_plan is not None):
            return self._last_plan
        prepared = self._prepare_all(snapshot)
        base_key = self._base_key(snapshot, prepared)
        if (self.debug_rebuild or self._base is None
                or base_key != self._base_cache_key):
            registry = _PickRegistry.create(snapshot.document_id)
            self._base = (_base_visible(snapshot, prepared),
                          _base_pick(snapshot, prepared, registry),
                          tuple(registry.entries))
            self._base_cache_key = base_key
        visible_base, pick_base, base_entries = self._base
        dynamic = _DynamicPickIds(snapshot.document_id, len(base_entries))
        visible = tuple(visible_base) + _selection_visible(snapshot, prepared)
        pick = tuple(pick_base) + _dynamic_pick(snapshot, prepared, dynamic)
        entries = (base_entries if not dynamic.entries
                   else base_entries + tuple(dynamic.entries))
        plan = RenderPlan(
            document_id=snapshot.document_id, revision=int(snapshot.revision),
            edit_mode=snapshot.edit_mode, edit_sub_mode=snapshot.edit_sub_mode,
            layers=tuple(sorted(visible, key=lambda item: item.order)),
            pick=PickPlan(layers=tuple(sorted(pick, key=lambda item: item.order)),
                          entries=entries))
        if not force and not self.debug_rebuild:
            self._last_key = key
            self._last_plan = plan
        return plan

    @staticmethod
    def _split_snapshot(snapshot, excluded):
        excluded = {int(value) for value in excluded}
        static_patterns = tuple(pattern for pattern in snapshot.patterns
                                if int(pattern.uuid) not in excluded)
        static_sewings = tuple(
            sewing for sewing in snapshot.sewings
            if int(sewing.side1.pattern_uuid) not in excluded
            and int(sewing.side2.pattern_uuid) not in excluded)
        dynamic_sewings = tuple(
            sewing for sewing in snapshot.sewings
            if int(sewing.side1.pattern_uuid) in excluded
            or int(sewing.side2.pattern_uuid) in excluded)
        # A seam that joins a moved pattern to a still one is redrawn, and it
        # needs both patterns' transforms: the still one comes along for its
        # transform alone and is not drawn a second time.
        needed = {int(sewing.side1.pattern_uuid) for sewing in dynamic_sewings}
        needed |= {int(sewing.side2.pattern_uuid) for sewing in dynamic_sewings}
        dynamic_patterns = tuple(
            pattern if int(pattern.uuid) in excluded
            else replace(pattern, draw=False)
            for pattern in snapshot.patterns
            if int(pattern.uuid) in excluded or int(pattern.uuid) in needed)
        static = replace(snapshot, patterns=static_patterns, sewings=static_sewings,
                         transform_dirty_pattern_uuids=(),
                         geometry_dirty_pattern_uuids=())
        dynamic = replace(snapshot, patterns=dynamic_patterns, sewings=dynamic_sewings,
                          transform_dirty_pattern_uuids=(),
                          geometry_dirty_pattern_uuids=())
        return static, dynamic

    @staticmethod
    def _static_key(snapshot, excluded):
        excluded = {int(value) for value in excluded}
        return (snapshot.document_id, snapshot.edit_mode, snapshot.edit_sub_mode,
                snapshot.display, snapshot.selection,
                tuple((int(pattern.uuid), int(pattern.geometry_revision),
                       np.asarray(pattern.transform, dtype=np.float32).tobytes(),
                       bool(pattern.invalid), tuple(pattern.fill_color),
                       bool(pattern.selected))
                      for pattern in snapshot.patterns
                      if int(pattern.uuid) not in excluded),
                tuple((int(sewing.uuid), int(sewing.geometry_revision),
                       tuple(sewing.color), bool(sewing.selected))
                      for sewing in snapshot.sewings
                      if int(sewing.side1.pattern_uuid) not in excluded
                      and int(sewing.side2.pattern_uuid) not in excluded))

    def build_transform_split(self, snapshot: DocumentSnapshot):
        """Return a cached static plan and a small plan for moved patterns."""
        excluded = tuple(int(value) for value in snapshot.transform_dirty_pattern_uuids)
        if not excluded:
            return self.build(snapshot), None
        static_snapshot, dynamic_snapshot = self._split_snapshot(snapshot, excluded)
        key = self._static_key(snapshot, excluded)
        static_plan = self._static_cache.get(key)
        if static_plan is None:
            static_plan = build_plan(static_snapshot)
            self._static_cache[key] = static_plan
            while len(self._static_cache) > 8:
                self._static_cache.pop(next(iter(self._static_cache)))
        dynamic_plan = build_plan(dynamic_snapshot)
        return static_plan, dynamic_plan
