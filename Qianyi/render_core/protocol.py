"""Plain data exchanged between an editor model and a rendering frontend.

The boundary is arrays, not one object per element: a pattern carries its
geometry as concatenated float32 positions with per-path offsets, and its
elements as integer uuid columns. A frontend that rebuilds a layer after a
selection change then filters with NumPy instead of walking one Python object
per point, which is what a click has to pay for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple

import numpy as np


Array = np.ndarray
Color = Tuple[float, float, float, float]


class Primitive(str, Enum):
    """Primitive names understood by the frontend adapters."""

    LINES = "LINES"
    POINTS = "POINTS"
    TRIS = "TRIS"


class BlendMode(str, Enum):
    """Blend state requested by a visible layer."""

    ALPHA = "ALPHA"
    NONE = "NONE"


class LayerKind(str, Enum):
    """Stable semantic names for grouped editor layers."""

    OUTLINE = "outline"
    GUIDE = "guide"
    SELECTED_OUTLINE = "selected_outline"
    SELECTED_EDGE = "selected_edge"
    VERTEX = "vertex"
    SPLINE_POINT = "spline_point"
    SELECTED_HANDLE_LINE = "selected_handle_line"
    SELECTED_HANDLE = "selected_handle"
    SELECTED_VERTEX = "selected_vertex"
    SEWING = "sewing"
    SEWING_CONNECTOR = "sewing_connector"
    SEWING_POINT = "sewing_point"
    PATTERN_FILL = "pattern_fill"
    ID_EDGE = "id_edge"
    ID_HANDLE = "id_handle"
    ID_POINT = "id_point"
    ID_SEWING = "id_sewing"
    ID_SEWING_POINT = "id_sewing_point"
    ID_PATTERN_FILL = "id_pattern_fill"


def _readonly_array(value, dtype, shape_tail=None) -> Array:
    """Return a contiguous immutable array at the plan boundary."""
    array = np.ascontiguousarray(np.asarray(value, dtype=dtype))
    if shape_tail is not None and array.ndim != len(shape_tail) + 1:
        raise ValueError(f"expected an array with {len(shape_tail) + 1} dimensions")
    if shape_tail is not None and tuple(array.shape[1:]) != tuple(shape_tail):
        raise ValueError(f"expected trailing shape {shape_tail}, got {array.shape}")
    array.setflags(write=False)
    return array


def _points(value) -> Array:
    """An (N, 2) position column; None is an empty one."""
    if value is None:
        return _readonly_array(np.zeros((0, 2), dtype=np.float32), np.float32, (2,))
    return _readonly_array(value, np.float32, (2,))


def _indices(value, width: int) -> Array:
    array = _readonly_array(value, np.int32, (width,))
    if array.size and int(array.min()) < 0:
        raise ValueError("indices cannot be negative")
    return array


def _offsets(value, count: int) -> Array:
    """Path boundaries into a position column: offsets[i] starts path i."""
    if value is None:
        array = _readonly_array(np.zeros((1,), dtype=np.int32), np.int32)
    else:
        array = _readonly_array(value, np.int32)
    if array.ndim != 1 or array.size < 1:
        raise ValueError("offsets must be a one-dimensional array with one entry")
    if int(array[0]) != 0 or int(array[-1]) != int(count):
        raise ValueError("offsets must run from zero to the number of points")
    if array.size > 1 and np.any(np.diff(array) < 0):
        raise ValueError("offsets cannot decrease")
    return array


def _ids(value) -> Array:
    """An element-uuid column, one entry per path or per point."""
    if value is None:
        return _readonly_array(np.zeros((0,), dtype=np.int32), np.int32)
    array = _readonly_array(value, np.int32)
    if array.ndim != 1:
        raise ValueError("an uuid column must be one-dimensional")
    return array


def _flags(value) -> Array:
    if value is None:
        return _readonly_array(np.zeros((0,), dtype=np.bool_), np.bool_)
    array = _readonly_array(value, np.bool_)
    if array.ndim != 1:
        raise ValueError("a flag column must be one-dimensional")
    return array


def _transform(value) -> Array:
    array = np.asarray(value, dtype=np.float32)
    if array.shape == (2, 3):
        result = array
    elif array.shape == (3, 3):
        if not np.allclose(array[2], (0.0, 0.0, 1.0)):
            raise ValueError("a 3x3 affine transform must have a homogeneous last row")
        result = array[:2]
    else:
        raise ValueError("transform must have shape (2, 3) or (3, 3)")
    return _readonly_array(result, np.float32, (3,))


@dataclass(frozen=True)
class PathSnapshot:
    """One open or closed curve, for the few guides that are not a column."""

    points: Array
    closed: bool = False
    pattern_uuid: Optional[int] = None
    element_uuid: int = -1
    kind: str = "edge"
    selected: bool = False
    color: Optional[Color] = None

    def __post_init__(self):
        object.__setattr__(self, "points", _points(self.points))
        if self.points.shape[0] < 2:
            raise ValueError("a path needs at least two points")


@dataclass(frozen=True)
class PointSnapshot:
    """One logical point, for the few that carry their own identity."""

    position: Tuple[float, float]
    element_uuid: int
    kind: str = "vertex"
    pattern_uuid: Optional[int] = None
    selected: bool = False
    visible: bool = True

    def __post_init__(self):
        position = tuple(float(value) for value in self.position)
        if len(position) != 2:
            raise ValueError("a point needs two coordinates")
        object.__setattr__(self, "position", position)


@dataclass(frozen=True)
class PatternSnapshot:
    """Geometry and display state for one pattern instance.

    Every column is in the pattern's own space; the builder applies the
    transform. The line columns hold the outline and the internal lines as one
    concatenated column, so path i is line_points[line_offsets[i]:
    line_offsets[i + 1]] and its element is line_uuids[i].
    """

    uuid: int
    transform: Array
    line_points: Optional[Array] = None
    line_offsets: Optional[Array] = None
    line_uuids: Optional[Array] = None
    line_closed: Optional[Array] = None
    line_internal: Optional[Array] = None
    vertex_points: Optional[Array] = None
    vertex_uuids: Optional[Array] = None
    spline_points: Optional[Array] = None
    spline_uuids: Optional[Array] = None
    spline_edge_uuids: Optional[Array] = None
    handle_points: Optional[Array] = None
    handle_uuids: Optional[Array] = None
    handle_edge_uuids: Optional[Array] = None
    handle_line_points: Optional[Array] = None
    handle_slots: Optional[Array] = None
    fill_positions: Optional[Array] = None
    fill_indices: Optional[Array] = None
    fill_color: Color = (0.85, 0.85, 0.9, 0.5)
    selected: bool = False
    invalid: bool = False
    invalid_marker: Optional[Tuple[float, float]] = None
    # False for a pattern a split plan only needs the transform of: the seam
    # that joins it to a moved pattern is redrawn, the pattern itself is not.
    draw: bool = True
    guide_paths: Tuple[PathSnapshot, ...] = ()
    geometry_revision: int = 0
    transform_revision: int = 0

    def __post_init__(self):
        object.__setattr__(self, "transform", _transform(self.transform))
        points = _points(self.line_points)
        offsets = _offsets(self.line_offsets, points.shape[0])
        object.__setattr__(self, "line_points", points)
        object.__setattr__(self, "line_offsets", offsets)
        object.__setattr__(self, "line_uuids", _ids(self.line_uuids))
        object.__setattr__(self, "line_closed", _flags(self.line_closed))
        object.__setattr__(self, "line_internal", _flags(self.line_internal))
        path_count = offsets.shape[0] - 1
        for name in ("line_uuids", "line_closed", "line_internal"):
            if getattr(self, name).shape[0] != path_count:
                raise ValueError(f"{name} must hold one entry per path")
        object.__setattr__(self, "vertex_points", _points(self.vertex_points))
        object.__setattr__(self, "vertex_uuids", _ids(self.vertex_uuids))
        object.__setattr__(self, "spline_points", _points(self.spline_points))
        object.__setattr__(self, "spline_uuids", _ids(self.spline_uuids))
        object.__setattr__(self, "spline_edge_uuids", _ids(self.spline_edge_uuids))
        object.__setattr__(self, "handle_points", _points(self.handle_points))
        object.__setattr__(self, "handle_uuids", _ids(self.handle_uuids))
        object.__setattr__(self, "handle_edge_uuids", _ids(self.handle_edge_uuids))
        object.__setattr__(self, "handle_line_points", _points(self.handle_line_points))
        object.__setattr__(self, "handle_slots", _ids(self.handle_slots))
        if self.invalid_marker is not None:
            marker = tuple(float(value) for value in self.invalid_marker)
            if len(marker) != 2:
                raise ValueError("an invalid marker needs two coordinates")
            object.__setattr__(self, "invalid_marker", marker)
        if self.fill_positions is not None:
            object.__setattr__(self, "fill_positions", _points(self.fill_positions))
        if self.fill_indices is not None:
            object.__setattr__(self, "fill_indices", _indices(self.fill_indices, 3))


@dataclass(frozen=True)
class SewingSideSnapshot:
    """One directed sewing side, as the polylines it is drawn as."""

    pattern_uuid: int
    uuid: int
    points: Optional[Array] = None
    offsets: Optional[Array] = None
    end_points: Tuple[PointSnapshot, ...] = ()
    pointed: bool = False
    selected: bool = False

    def __post_init__(self):
        points = _points(self.points)
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "offsets", _offsets(self.offsets, points.shape[0]))


@dataclass(frozen=True)
class SewingSnapshot:
    """A sewing, and the connector lines it shows while it is selected.

    Each half of a connector is kept in its own side's pattern space, so a
    pattern that moves takes its half with it instead of leaving the line
    where the seam used to be.
    """

    uuid: int
    side1: SewingSideSnapshot
    side2: SewingSideSnapshot
    connector_side1: Optional[Array] = None
    connector_side2: Optional[Array] = None
    selected: bool = False
    color: Color = (0.8, 0.8, 0.8, 1.0)
    geometry_revision: int = 0

    def __post_init__(self):
        object.__setattr__(self, "connector_side1", _points(self.connector_side1))
        object.__setattr__(self, "connector_side2", _points(self.connector_side2))


@dataclass(frozen=True)
class SelectionState:
    """What the editor has selected, by element uuid.

    point_uuids are the selected vertices, spline points and handles: they
    are all points of the outline to the editor, and each one is drawn from
    the column it sits in. handle_edge_uuids are the edges whose handles are
    drawn: the selected edges and the edges a selected point belongs to. The
    pick pass asks a wider question - an edge whose own points are selected is
    pickable too - and answers it from the same columns.
    """

    edge_uuids: Tuple[int, ...] = ()
    point_uuids: Tuple[int, ...] = ()
    handle_edge_uuids: Tuple[int, ...] = ()


@dataclass(frozen=True)
class DisplayState:
    """Display values needed by the neutral builder."""

    line_color: Color = (0.2, 0.2, 0.8, 0.8)
    selected_line_color: Color = (1.0, 0.62, 0.12, 1.0)
    selected_edge_color: Color = (1.0, 1.0, 0.0, 1.0)
    handle_line_color: Color = (0.0, 1.0, 0.0, 1.0)
    handle_point_color: Color = (1.0, 1.0, 1.0, 1.0)
    point_color: Color = (0.6, 0.6, 0.2, 1.0)
    spline_color: Color = (1.0, 0.2, 0.0, 0.8)
    selected_point_color: Color = (1.0, 1.0, 0.0, 1.0)
    invalid_color: Color = (1.0, 0.25, 0.2, 1.0)
    sewing_color: Color = (0.8, 0.8, 0.8, 1.0)
    show_grain_dir: bool = False
    display_mode: str = "SOLID"


@dataclass(frozen=True)
class DocumentSnapshot:
    """Complete neutral input for one editor frame."""

    document_id: str
    revision: int
    patterns: Tuple[PatternSnapshot, ...] = ()
    sewings: Tuple[SewingSnapshot, ...] = ()
    edit_mode: str = "PATTERN"
    edit_sub_mode: str = ""
    display: DisplayState = field(default_factory=DisplayState)
    selection: SelectionState = field(default_factory=SelectionState)
    transform_dirty_pattern_uuids: Tuple[int, ...] = ()
    geometry_dirty_pattern_uuids: Tuple[int, ...] = ()


@dataclass(frozen=True)
class PickEntry:
    """A stable logical target returned by every frontend."""

    document_id: str
    pattern_uuid: int
    kind: str
    element_uuid: int


@dataclass(frozen=True)
class RenderLayer:
    """One immutable visible or pickable batch description."""

    name: str
    kind: LayerKind
    primitive: Primitive
    positions: Array
    indices: Optional[Array] = None
    colors: Optional[Array] = None
    pick_ids: Optional[Array] = None
    line_width: float = 1.0
    point_size: float = 1.0
    blend: BlendMode = BlendMode.ALPHA
    order: int = 0

    def __post_init__(self):
        object.__setattr__(self, "positions", _points(self.positions))
        if self.indices is not None:
            width = 3 if self.primitive == Primitive.TRIS else 2
            object.__setattr__(self, "indices", _indices(self.indices, width))
        if self.colors is not None:
            colors = _readonly_array(self.colors, np.float32, (4,))
            if colors.shape[0] != self.positions.shape[0]:
                raise ValueError("color count must match position count")
            object.__setattr__(self, "colors", colors)
        if self.pick_ids is not None:
            pick_ids = _readonly_array(self.pick_ids, np.int32)
            if pick_ids.shape != (self.positions.shape[0],):
                raise ValueError("pick id count must match position count")
            object.__setattr__(self, "pick_ids", pick_ids)
        if self.line_width < 0.0 or self.point_size < 0.0:
            raise ValueError("line width and point size cannot be negative")


@dataclass(frozen=True)
class PickPlan:
    """Pick layers and their logical ID table."""

    layers: Tuple[RenderLayer, ...]
    entries: Tuple[Optional[PickEntry], ...]

    def resolve(self, pick_id: int) -> Optional[PickEntry]:
        if pick_id < 0 or pick_id >= len(self.entries):
            return None
        return self.entries[pick_id]


@dataclass(frozen=True)
class RenderPlan:
    """Visible layers and the matching frontend-neutral pick plan."""

    document_id: str
    revision: int
    edit_mode: str
    edit_sub_mode: str
    layers: Tuple[RenderLayer, ...]
    pick: PickPlan
