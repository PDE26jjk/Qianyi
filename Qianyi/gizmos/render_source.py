"""Blender-to-neutral snapshot adapter for the pattern editor.

Everything that needs Blender lives here. A pattern's geometry is read once and
kept until the model says it changed; a frame then costs the transforms, the
selection and the handful of flags that follow the editor, which is what makes
a click cheap.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Optional

import numpy as np

from .. import global_data
from ..model import sewing_geometry
from ..model.sewing import calc_sewing_side_render_points
from ..render_core import (
    DisplayState,
    DocumentSnapshot,
    PathSnapshot,
    PatternSnapshot,
    PointSnapshot,
    SelectionState,
    SewingSideSnapshot,
    SewingSnapshot,
)
from .sewing_renderer import BROKEN_SEAM_COLOR, connector_lines


def _matrix_2x3(pattern) -> np.ndarray:
    matrix = np.asarray(pattern.calc_matrix(), dtype=np.float32)
    return np.ascontiguousarray(
        np.column_stack((matrix[:2, :2], matrix[:2, 3])), dtype=np.float32)


def _xy(value) -> tuple:
    return float(value[0]), float(value[1])


def _column(values) -> np.ndarray:
    """An (N, 2) column out of the model's own points."""
    if not len(values):
        return np.zeros((0, 2), dtype=np.float32)
    return np.ascontiguousarray(np.asarray([_xy(value) for value in values],
                                           dtype=np.float32))


def _edge_points(edge) -> np.ndarray:
    points = edge.render_points
    if points is None:
        return np.zeros((0, 2), dtype=np.float32)
    return np.ascontiguousarray(np.asarray(points, dtype=np.float32).reshape((-1, 2)))


def _fabric_fill_color(pattern):
    """The fill colour of a pattern, through the editor's own rule."""
    from .temp_draw_manager import fabric_fill_color

    return fabric_fill_color(pattern)


def _mesh_fill(pattern):
    """Read the optional flat mesh as neutral triangle data for Pattern picks."""
    obj = pattern.mesh_object
    if obj is None or getattr(obj, "type", None) != "MESH":
        return None, None
    mesh = obj.data
    mesh.calc_loop_triangles()
    if len(mesh.vertices) == 0 or len(mesh.loop_triangles) == 0:
        return None, None
    vertices = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    positions = np.ascontiguousarray(vertices[:, :2] * 1000.0, dtype=np.float32)
    triangles = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles.ravel())
    return positions, triangles


def _symmetry_path(pattern) -> tuple:
    sketch = pattern.sketch
    if sketch is None or sketch.symmetry_axis == "OFF" or pattern.render_points is None:
        return ()
    points = np.asarray(pattern.render_points, dtype=np.float32)
    if points.size == 0:
        return ()
    axis = np.stack((points.min(axis=0), points.max(axis=0)))
    axis[:, 1 if sketch.symmetry_axis == "X" else 0] = float(sketch.symmetry_offset)
    return (PathSnapshot(points=axis, pattern_uuid=int(pattern.global_uuid),
                         element_uuid=-1, kind="symmetry",
                         color=(0.12, 0.85, 0.95, 0.82)),)


def _grain_paths(pattern) -> tuple:
    """The grain arrow as separate segments: the shaft and both sides of the head."""
    if pattern.render_points is None or len(pattern.render_points) == 0:
        return ()
    center = np.asarray(pattern.center, dtype=np.float32)
    bbox = pattern.get_bbox()
    size = float(min(bbox[1] - bbox[0]))
    length = max(size * 0.25, 1.0)
    angle = float(pattern.grain_dir) + math.pi / 2.0
    direction = np.asarray((math.cos(angle), math.sin(angle)), dtype=np.float32)
    normal = np.asarray((-direction[1], direction[0]), dtype=np.float32)
    tip = center + direction * length
    head_length = length * 0.25
    head_width = length * 0.12
    head1 = tip - direction * head_length + normal * head_width
    head2 = tip - direction * head_length - normal * head_width
    return tuple(
        PathSnapshot(points=np.asarray((start, end), dtype=np.float32),
                     pattern_uuid=int(pattern.global_uuid), element_uuid=-1,
                     kind="grain", color=(0.5, 0.5, 0.5, 1.0))
        for start, end in ((center, tip), (head1, tip), (head2, tip)))


def _pattern_geometry(pattern, display, include_fill: bool, show_symmetry: bool) -> dict:
    """The columns one pattern's geometry is handed over as, in pattern space."""
    if not pattern.initialized:
        pattern.initialize()
        pattern.initialized = True
    if pattern.need_render_update:
        pattern.update_render_line()
        pattern.update_render_vertex()
        pattern.update_render_spline_point()
        pattern.need_render_update = False

    edges = [(edge, False) for edge in pattern.edges]
    edges.extend((edge, True) for line in pattern.internal_lines for edge in line.edges)

    line_points, line_offsets, line_uuids, line_internal = [], [0], [], []
    offset = 0
    for edge, internal in edges:  # loop: one drawn path per edge of the model
        points = _edge_points(edge)
        if len(points) < 2:
            continue
        line_points.append(points)
        offset += len(points)
        line_offsets.append(offset)
        line_uuids.append(int(edge.global_uuid))
        line_internal.append(internal)

    spline_points, spline_uuids, spline_edge_uuids = [], [], []
    handle_points, handle_uuids, handle_edge_uuids = [], [], []
    handle_slots, handle_lines = [], []
    for edge, _internal in edges:  # loop: the points one edge owns
        for point in edge.spline_points:
            spline_points.append(_xy(point.co))
            spline_uuids.append(int(point.global_uuid))
            spline_edge_uuids.append(int(edge.global_uuid))
        for slot, (handle, handle_type) in enumerate(
                ((edge.handle1, edge.handle1_type),
                 (edge.handle2, edge.handle2_type)), 1):
            if handle_type == "VECTOR":
                continue
            endpoint = edge.vertex0.co if slot == 1 else edge.vertex1.co
            handle_points.append(_xy(handle.co))
            handle_uuids.append(int(handle.global_uuid))
            handle_edge_uuids.append(int(edge.global_uuid))
            handle_slots.append(slot)
            handle_lines.append(_xy(endpoint))
            handle_lines.append(_xy(handle.co))

    fill_positions, fill_indices = _mesh_fill(pattern) if include_fill else (None, None)
    guides = []
    if show_symmetry:
        guides.extend(_symmetry_path(pattern))
    if display.show_grain_dir:
        guides.extend(_grain_paths(pattern))

    return {
        "line_points": (np.concatenate(line_points, axis=0) if line_points
                        else np.zeros((0, 2), dtype=np.float32)),
        "line_offsets": np.asarray(line_offsets, dtype=np.int32),
        "line_uuids": np.asarray(line_uuids, dtype=np.int32),
        "line_closed": np.zeros(len(line_uuids), dtype=np.bool_),
        "line_internal": np.asarray(line_internal, dtype=np.bool_),
        "vertex_points": _column([vertex.co for vertex in pattern.vertices]),
        "vertex_uuids": np.asarray([int(vertex.global_uuid)
                                    for vertex in pattern.vertices], dtype=np.int32),
        "spline_points": _column(spline_points),
        "spline_uuids": np.asarray(spline_uuids, dtype=np.int32),
        "spline_edge_uuids": np.asarray(spline_edge_uuids, dtype=np.int32),
        "handle_points": _column(handle_points),
        "handle_uuids": np.asarray(handle_uuids, dtype=np.int32),
        "handle_edge_uuids": np.asarray(handle_edge_uuids, dtype=np.int32),
        "handle_slots": np.asarray(handle_slots, dtype=np.int32),
        "handle_line_points": _column(handle_lines),
        "fill_positions": fill_positions,
        "fill_indices": fill_indices,
        "guide_paths": tuple(guides),
    }


def _side_end_points(side) -> tuple:
    """The two ends of every run a side is drawn as, in pattern space."""
    pattern = side.pattern
    if pattern is None:
        return ()
    result = []
    try:
        runs = sewing_geometry.side_runs(side)
    except ValueError:
        return ()
    for _span, run, start, travel in runs:  # loop: one drawn run supplies two ends
        for kind, distance in (("sewing_start", start),
                               ("sewing_end", start + travel)):
            try:
                _edge, _position, point = sewing_geometry.run_place(run, distance)
            except ValueError:
                continue
            result.append(PointSnapshot(_xy(point), int(side.global_uuid), kind,
                                        int(pattern.global_uuid)))
    return tuple(result)


def _side_geometry(side, polylines):
    """One side as a column of the polylines it is drawn as."""
    pattern = side.pattern
    if pattern is None:
        return SewingSideSnapshot(-1, int(side.global_uuid)), []
    drawn = [np.ascontiguousarray(np.asarray(points, dtype=np.float32).reshape((-1, 2)))
             for points in polylines]
    drawn = [points for points in drawn if len(points) >= 2]
    offsets = np.asarray([0] + np.cumsum([len(points) for points in drawn]).tolist(),
                         dtype=np.int32)
    column = (np.concatenate(drawn, axis=0) if drawn else None)
    snapshot = SewingSideSnapshot(pattern_uuid=int(pattern.global_uuid),
                                  uuid=int(side.global_uuid),
                                  points=column, offsets=offsets)
    return snapshot, drawn


def _sewing_geometry(sewing, polylines1, polylines2):
    """Both sides of one seam, and the polylines they are drawn as."""
    side1, drawn1 = _side_geometry(sewing.side1, polylines1)
    side2, drawn2 = _side_geometry(sewing.side2, polylines2)
    return side1, side2, drawn1, drawn2


def _connector_halves(sewing, drawn1, drawn2):
    """The connector lines of one seam, in each side's own pattern space.

    Only a selected seam shows them, so they are computed the first time the
    seam is selected instead of for every seam of the project - and keeping
    each half in its own side's space is what lets a moved pattern take its
    half of every connector with it.
    """
    if (not drawn1 or not drawn2 or sewing.pattern1 is None
            or sewing.pattern2 is None):
        return None
    lines = connector_lines(drawn1, drawn2)
    if not lines:
        return None
    first = np.ascontiguousarray(
        np.asarray([pair[0] for pair in lines], dtype=np.float32).reshape((-1, 2)))
    second = np.ascontiguousarray(
        np.asarray([pair[1] for pair in lines], dtype=np.float32).reshape((-1, 2)))
    return first, second


def _symmetry_state(pattern):
    """The symmetry axis a pattern draws, as a frame has to notice it change."""
    sketch = pattern.sketch
    if sketch is None:
        return None
    return (str(sketch.symmetry_axis), round(float(sketch.symmetry_offset), 6))


@dataclass
class _PatternEntry:
    """One pattern's cached geometry and the snapshot built from it."""

    geometry_key: tuple
    geometry: dict
    revision: int
    state_key: Optional[tuple] = None
    snapshot: Optional[PatternSnapshot] = None


@dataclass
class _SewingEntry:
    """One seam's cached geometry and the snapshot built from it."""

    side1: SewingSideSnapshot
    side2: SewingSideSnapshot
    drawn1: list
    drawn2: list
    model_revision: int
    connectors: Optional[tuple] = None
    ends: dict = field(default_factory=dict)
    state_key: Optional[tuple] = None
    snapshot: Optional[SewingSnapshot] = None


class BlenderSnapshotSource:
    """Build neutral snapshots while keeping Blender access in this adapter."""

    def __init__(self):
        self._revision = 0
        self._state = None
        self._pattern_cache: dict = {}
        self._sewing_cache: dict = {}
        self._transform_states: dict = {}
        self._selection_signature = None
        self._selection_state = None
        self._last_input_signature = None
        self._last_snapshot = None

    def clear(self):
        self._revision = 0
        self._state = None
        self._pattern_cache.clear()
        self._sewing_cache.clear()
        self._transform_states.clear()
        self._selection_signature = None
        self._selection_state = None
        self._last_input_signature = None
        self._last_snapshot = None

    @staticmethod
    def _display(qmyi) -> DisplayState:
        return DisplayState(
            show_grain_dir=bool(qmyi.show_grain_dir),
            display_mode=str(qmyi.pattern_display_mode),
        )

    @staticmethod
    def _input_signature(project, qmyi, display, pointed_side_uuid, show_symmetry,
                         edge_uuids, point_uuids, sewing_uuids):
        """Everything a frame reads that a redraw could have changed.

        A frame that changes none of it is handed the snapshot it built last
        time, so a pan costs the signature and nothing else. Anything the
        editor reads per frame has to be in here, or a change to it would be
        taken for no change at all.
        """
        patterns = tuple(
            (int(pattern.global_uuid), bool(pattern.need_render_update),
             tuple(round(float(value), 6) for value in pattern.anchor),
             round(float(pattern.rotation), 9), bool(pattern.is_mirror),
             bool(pattern.is_selected), bool(pattern.is_invalid),
             round(float(pattern.grain_dir), 9), _fabric_fill_color(pattern),
             _symmetry_state(pattern))
            for pattern in project.patterns)
        sewings = tuple(
            (int(sewing.global_uuid), bool(sewing.need_render_update),
             int(sewing.render_revision), bool(sewing.stitch_error),
             tuple(float(value) for value in sewing.color))
            for sewing in project.sewings)
        return (str(getattr(project, "global_uuid", project.name)), patterns, sewings,
                edge_uuids, point_uuids, sewing_uuids, str(qmyi.edit_mode),
                str(qmyi.edit_sub_mode), display, pointed_side_uuid,
                bool(show_symmetry))

    def _selection(self, edge_uuids, point_uuids, patterns) -> SelectionState:
        """The selection, and the edges whose handles the editor draws for it.

        A selected handle or spline point draws the handles of the edge it
        belongs to, and a pattern's own vertex draws none. The edges come from
        the columns the geometry was read into: asking the model for the parent
        of every selected point is what a box that selects everything cannot
        afford, and an undo leaves that lookup without its cache.
        """
        signature = (edge_uuids, point_uuids,
                     tuple(int(pattern.geometry_revision) for pattern in patterns))
        if (signature == self._selection_signature
                and self._selection_state is not None):
            return self._selection_state
        points = np.asarray(point_uuids, dtype=np.int32)
        handle_edges = set(edge_uuids)
        if points.size:
            for pattern in patterns:  # loop: one pattern's own points per step
                for uuids, edges in ((pattern.handle_uuids, pattern.handle_edge_uuids),
                                     (pattern.spline_uuids, pattern.spline_edge_uuids)):
                    if not uuids.size:
                        continue
                    mask = np.isin(uuids, points)
                    if mask.any():
                        handle_edges.update(np.unique(edges[mask]).tolist())
        state = SelectionState(edge_uuids=edge_uuids, point_uuids=point_uuids,
                               handle_edge_uuids=tuple(sorted(handle_edges)))
        self._selection_signature = signature
        self._selection_state = state
        return state

    def _pattern_snapshot(self, pattern, display, show_symmetry) -> PatternSnapshot:
        uuid = int(pattern.global_uuid)
        # The mesh is read whatever the display mode is: only the solid fill
        # is drawn from it, but the pattern field is picked through it in every
        # mode, and a mode that left it out made every pattern unpickable.
        include_fill = True
        geometry_key = (bool(display.show_grain_dir), bool(show_symmetry),
                        round(float(pattern.grain_dir), 9), _symmetry_state(pattern))
        entry = self._pattern_cache.get(uuid)
        if (entry is None or pattern.need_render_update
                or entry.geometry_key != geometry_key):
            geometry = _pattern_geometry(pattern, display, include_fill, show_symmetry)
            revision = 1 if entry is None else entry.revision + 1
            entry = _PatternEntry(geometry_key, geometry, revision)
            self._pattern_cache[uuid] = entry
        transform = _matrix_2x3(pattern)
        invalid_marker = (_xy(pattern.invalid_point)
                          if pattern.is_invalid and pattern.invalid_point is not None
                          else None)
        fill_color = _fabric_fill_color(pattern)
        state_key = (transform.tobytes(), bool(pattern.is_selected),
                     bool(pattern.is_invalid), invalid_marker, fill_color)
        if entry.state_key != state_key or entry.snapshot is None:
            entry.snapshot = PatternSnapshot(
                uuid=uuid, transform=transform,
                selected=bool(pattern.is_selected),
                invalid=bool(pattern.is_invalid),
                invalid_marker=invalid_marker,
                fill_color=fill_color,
                geometry_revision=entry.revision,
                **entry.geometry)
            entry.state_key = state_key
        return entry.snapshot

    def _sewing_snapshot(self, sewing, pointed_side_uuid,
                         needed: bool) -> SewingSnapshot:
        uuid = int(sewing.global_uuid)
        entry = self._sewing_cache.get(uuid)
        model_revision = int(sewing.render_revision)
        if needed and (entry is None or entry.model_revision != model_revision
                       or sewing.need_render_update):
            # The model owns the walk and the flag: leaving it set would make
            # every frame walk every seam again. Only the mode that draws seams
            # asks for them - walking all of them after an undo is seconds, and
            # no other mode shows a seam.
            try:
                walked = sewing.update()
            except ValueError:
                # A side whose spans cannot be walked keeps its mark, so the
                # next frame tries again; this one draws nothing for the seam.
                walked = ((), ())
            if walked is None:
                # The seam was already up to date and the model walked nothing,
                # so this walks it once to fill the cache.
                walked = (calc_sewing_side_render_points(sewing.side1),
                          calc_sewing_side_render_points(sewing.side2))
            # Read after the update: bringing the seam up to date is what moves
            # the revision, and an entry that kept the one from before it would
            # be rebuilt again on the very next frame.
            model_revision = int(sewing.render_revision)
            side1, side2, drawn1, drawn2 = _sewing_geometry(sewing, *walked)
            entry = _SewingEntry(side1, side2, drawn1, drawn2, model_revision)
            self._sewing_cache[uuid] = entry
        if entry is None:
            # Nothing is drawn for a seam outside sewing mode, so it is held
            # as an empty entry and walked the first time it is asked for.
            entry = _SewingEntry(
                SewingSideSnapshot(-1, int(sewing.side1.global_uuid)),
                SewingSideSnapshot(-1, int(sewing.side2.global_uuid)),
                [], [], -1)
            self._sewing_cache[uuid] = entry
        side1 = sewing.side1
        side2 = sewing.side2
        pointed1 = (pointed_side_uuid is not None
                    and int(side1.global_uuid) == int(pointed_side_uuid))
        pointed2 = (pointed_side_uuid is not None
                    and int(side2.global_uuid) == int(pointed_side_uuid))
        selected1 = bool(side1.is_selected)
        selected2 = bool(side2.is_selected)
        color = tuple(float(value) for value in
                      (BROKEN_SEAM_COLOR if sewing.stitch_error else sewing.color))
        if entry.model_revision >= 0:
            # Only what is on screen is computed: the connectors of a selected
            # seam, and the ends of the half under the pointer.
            if (selected1 or selected2) and entry.connectors is None:
                entry.connectors = _connector_halves(sewing, entry.drawn1,
                                                     entry.drawn2)
            for side, pointed in ((side1, pointed1), (side2, pointed2)):
                key = int(side.global_uuid)
                if pointed and key not in entry.ends:
                    entry.ends[key] = _side_end_points(side)
        state_key = (pointed1, pointed2, selected1, selected2, color,
                     entry.model_revision)
        if entry.state_key != state_key or entry.snapshot is None:
            halves = entry.connectors
            entry.snapshot = SewingSnapshot(
                uuid=uuid,
                side1=replace(entry.side1, pointed=pointed1, selected=selected1,
                              end_points=entry.ends.get(int(side1.global_uuid), ())),
                side2=replace(entry.side2, pointed=pointed2, selected=selected2,
                              end_points=entry.ends.get(int(side2.global_uuid), ())),
                connector_side1=(halves[0] if halves else None),
                connector_side2=(halves[1] if halves else None),
                selected=bool(selected1 or selected2),
                color=(*color, 1.0),
                geometry_revision=entry.model_revision)
            entry.state_key = state_key
        return entry.snapshot

    def _dirty_patterns(self, project):
        """Which patterns changed geometry, and which only moved."""
        transform_dirty, geometry_dirty = [], []
        for pattern in project.patterns:  # one cheap transform state per pattern
            uuid = int(pattern.global_uuid)
            state = (tuple(round(float(value), 6) for value in pattern.anchor),
                     round(float(pattern.rotation), 9), bool(pattern.is_mirror))
            previous = self._transform_states.get(uuid)
            if pattern.need_render_update:
                geometry_dirty.append(uuid)
            elif previous is not None and previous != state:
                transform_dirty.append(uuid)
            self._transform_states[uuid] = state
        return transform_dirty, geometry_dirty

    def snapshot(self, project, qmyi, pointed_side_uuid=None,
                 show_symmetry=True) -> DocumentSnapshot:
        display = self._display(qmyi)
        edge_uuids = tuple(int(entry.uuid) for entry in project.selected_edges)
        point_uuids = tuple(int(entry.uuid) for entry in project.selected_vertices)
        sewing_uuids = tuple(int(entry.uuid) for entry in project.selected_sewings)
        signature = self._input_signature(project, qmyi, display, pointed_side_uuid,
                                          show_symmetry, edge_uuids, point_uuids,
                                          sewing_uuids)
        if signature == self._last_input_signature and self._last_snapshot is not None:
            return self._last_snapshot

        transform_dirty, geometry_dirty = self._dirty_patterns(project)
        patterns = tuple(self._pattern_snapshot(pattern, display, show_symmetry)
                         for pattern in project.patterns)
        selection = self._selection(edge_uuids, point_uuids, patterns)
        need_sewings = str(qmyi.edit_mode) == "SEWING"
        sewings = tuple(self._sewing_snapshot(sewing, pointed_side_uuid,
                                              need_sewings)
                        for sewing in project.sewings)
        live_patterns = {int(pattern.global_uuid) for pattern in project.patterns}
        for uuid in list(self._pattern_cache):  # a pattern the project dropped
            if uuid not in live_patterns:
                del self._pattern_cache[uuid]
        live_sewings = {int(sewing.global_uuid) for sewing in project.sewings}
        for uuid in list(self._sewing_cache):
            if uuid not in live_sewings:
                del self._sewing_cache[uuid]

        document_id = str(getattr(project, "global_uuid", project.name))
        state = (signature,
                 tuple((int(pattern.uuid), int(pattern.geometry_revision))
                       for pattern in patterns),
                 tuple((int(sewing.uuid), int(sewing.geometry_revision))
                       for sewing in sewings))
        if state != self._state:
            self._revision += 1
            self._state = state
        snapshot = DocumentSnapshot(
            document_id=document_id, revision=self._revision, patterns=patterns,
            sewings=sewings, edit_mode=str(qmyi.edit_mode),
            edit_sub_mode=str(qmyi.edit_sub_mode), display=display,
            selection=selection,
            transform_dirty_pattern_uuids=tuple(transform_dirty),
            geometry_dirty_pattern_uuids=tuple(geometry_dirty))
        self._last_snapshot = replace(snapshot, transform_dirty_pattern_uuids=(),
                                      geometry_dirty_pattern_uuids=())
        # The dirty flags this pass has just cleared are part of the signature,
        # so the next frame is compared against the state this one left behind.
        self._last_input_signature = self._input_signature(
            project, qmyi, display, pointed_side_uuid, show_symmetry,
            edge_uuids, point_uuids, sewing_uuids)
        return snapshot
