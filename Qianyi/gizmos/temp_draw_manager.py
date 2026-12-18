import ctypes
import os
import time
from typing import List

import gpu
import bpy
import numpy as np
from gpu_extras.batch import batch_for_shader

from .color_points_renderer import MultiColorPointsRenderer
from ..model import sewing_geometry
from ..model.sewing import SewingOneSide
from ..model.qianyi_project import QianyiProject, edge_click_fraction, edge_point_at, sewing_half_directions
from ..utilities.console import console
from .edit_gizmos import Point, Line, Rect
from .moving_curve import MovingCurve, MovingCurveWhole
from .pattern_renderer import PatternRenderer
from .points_renderer import PointsRenderer
from ..utilities.coords_transform import create_2d_matrix, region2view_coord
from .. import global_data
from ..model.geometry import Edge2D, Vertex2D
from ..model.model_data import owner_pattern
from ..model.pattern import Pattern
from ..utilities.node_tree import get_active_node_tree
from .GizmosMeshRenderer import MeshRenderer
from .silhouette_guide import SilhouetteGuide
from .render_adapter import BlenderPlanAdapter
from .render_source import BlenderSnapshotSource
from ..render_core import PlanBuilder


INVALID_PATTERN_COLOR = (1.0, 0.25, 0.2, 1.0)
SELECTED_PATTERN_COLOR = (1.0, 0.62, 0.12, 1.0)
SELECTED_PATTERN_LINE_WIDTH = 3.0
SELECTED_EDGE_COLOR = (1.0, 1.0, 0.0, 1.0)
SELECTED_VERTEX_COLOR = (1.0, 1.0, 0.0, 1.0)

# The id pass draws into an offscreen render target, and a GPU resource may only
# be released while a draw context is current. A Python finalizer runs whenever
# the last reference goes - on unregister, on a package reload, at interpreter
# exit - and none of those has one: deleting the offscreen from
# ``TempDrawManager.__del__`` has taken Blender down inside
# ``gpu::GLContext::tex_free``. The offscreen is therefore owned *here*, keyed by
# the size the id pass asked for, for the life of the session: the manager only
# borrows it, and Blender's own GPU teardown releases it at exit.
_SESSION_OFFSCREENS: dict = {}


def session_offscreen(width: int, height: int):
    """The id pass's offscreen for one size, kept for the session."""
    key = (int(width), int(height))
    offscreen = _SESSION_OFFSCREENS.get(key)
    if offscreen is None:
        offscreen = gpu.types.GPUOffScreen(key[0], key[1], format="RGBA8")
        _SESSION_OFFSCREENS[key] = offscreen
    return offscreen


def _publish_frame_time(seconds: float) -> None:
    """Show the editor's own draw time in the status bar when asked to.

    The number is the maintainer's, not a user's: it is written on every
    redraw, so it stays off until QYI_PERF_STATUS (or global_data.perf_status)
    asks for it.
    """
    if not global_data.perf_status:
        return
    bpy.context.workspace.status_text_set(f"total time: {seconds * 1000:.2f} ms")


def handles_visible(edge) -> bool:
    """Whether an edge's handles are drawn - and so also pickable.

    The edge is selected, or one of the points it owns is: a handle and a spline
    point are moved through the handles of the edge they belong to, so selecting
    one of them has to keep that edge's handles on screen. Asking only the edge
    left them undrawn the moment the click moved the selection onto a point, so
    the second handle of a corner could not be picked any more.
    """
    if edge.is_selected:
        return True
    for point in (*edge.handles, *edge.spline_points):  # loop: this edge's points
        if point.is_selected:
            return True
    return False


# The point a tool would act on, drawn under the pointer while the tool is
# active: the same idea as the add-vertex tool's preview, for the tools that
# pick a point of the outline instead of an edge.
TOOL_POINT_COLOR = (0.2, 1.0, 1.0, 1.0)
TOOL_PIVOT_COLOR = (1.0, 0.55, 0.1, 1.0)
TOOL_TARGET_COLOR = (0.3, 1.0, 0.3, 1.0)
TOOL_LINE_COLOR = (1.0, 0.65, 0.15, 0.9)
# The points of a chain, shown while a seam half is being edited: what a dragged
# end snaps to. Smaller and quieter than a selected point, because they are there
# to be read, not to be taken.
SEWING_POINT_COLOR = (0.55, 0.6, 0.5, 1.0)
SEWING_POINT_SIZE = 6.0


def fabric_fill_color(pattern, alpha=0.5):
    """The fill colour of a pattern: its fabric's display colour, or a neutral grey.

    Display only - the fabric's colour is not part of the simulation payload.
    """
    # Pattern.fabric may allocate a default fabric. Drawing must not edit the project.
    fabric = global_data.uuid2obj.get(pattern.fabric_uuid)
    if fabric is None and pattern.fabric_uuid == -1 and pattern.project.fabrics:
        fabric = pattern.project.fabrics[0]
    rgb = tuple(fabric.color) if fabric is not None else (0.85, 0.85, 0.9)
    return (rgb[0], rgb[1], rgb[2], alpha)


class TempDrawManager:
    def __init__(self):
        self.last_edit_mode = None
        self.symmetry_preview = []
        self.symmetry_source = []
        self.symmetry_axis = None
        self.points: List[Point] = []
        self.lines: List[Line] = []
        self.moving_curves: List[MovingCurve] = []
        self.id_texture = None
        self.region_width = 0
        self.region_height = 0
        self.mouse_location = None
        # Points a tool wants drawn: (pattern uuid, point in that pattern's space).
        self.tool_points = []
        # The tool that drew them: a preview belongs to the tool that made it, and
        # switching tools has to take it off the screen, which nothing else does.
        self.tool_owner = ""
        # Line segments a tool wants drawn, in view space.
        self.tool_lines: List[Line] = []
        # One polyline a tool wants drawn, in view space: a whole outline is one
        # batch this way instead of a segment per pair of samples.
        self.tool_polyline = None
        # Set while a tool's modal gesture owns the preview: the tool's own
        # cursor preview then leaves it alone.
        self.preview_locked = False
        # What the id pass drew, id by id: the pair of a pattern and one of its
        # elements. An edge is shared by every member of its chain, so the pass
        # draws it once per member and each draw carries that member's own id -
        # the pair is what a pick reads back, and an element on its own never
        # says which member was under the pointer.
        self.pick_of_id = {}
        # The pick table the batched pass built, and the entries it was built
        # from: a view change redraws the pass without rebuilding the table.
        self.pick_table = {}
        self.pick_entries = None
        # ID rendering is much more expensive than the visible curve pass, so a
        # redraw that changes nothing it draws leaves it out. What it draws is
        # described by `_id_state`; `id_pass_dirty` carries the changes no state
        # can show - a geometry edit, a selection, an undo - and a caller that
        # must read the final view forces a pass of its own.
        self.id_pass_dirty = True
        self.last_id_pass_time = 0.0
        self.last_id_view_state = None
        self.last_id_mode_state = None
        self.last_id_state = None
        # (pattern, kind, element) under the pointer, as of the last id pass the
        # pointer read; "kind" is "edge", "vertex", "spline_point", "handle1",
        # "handle2", "sewing_side", "sewing_start" or "sewing_end". A tool that
        # reacts to a click reads it here, and the selection turns it into the
        # active pattern.
        self.hover_pick = None
        # The same hover as values. A deleted element takes its wrapper with
        # it, and reading a freed wrapper is an access violation inside
        # Blender rather than an exception Python can catch, so what the
        # pointer was over is remembered as uuids that can be checked against
        # the identity map without touching the object.
        self.hover_pick_uuids = None
        self.hover_object_uuid = None
        # Projection of the project's silhouette objects, drawn behind the
        # patterns. Built lazily: a GPU shader cannot be created before the draw
        # callback has a context.
        self.silhouette_guide = None
        self.snapshot_source = BlenderSnapshotSource()
        self.plan_builder = PlanBuilder()
        self.render_adapter = BlenderPlanAdapter()
        self.last_render_plan = None
        self.defer_id_for_transform = False
        # The batched path is the editor's renderer. QYI_DRAW_BACKEND=legacy
        # keeps the per-object path for a session that still needs it.
        self.use_batched_renderer = (os.environ.get("QYI_DRAW_BACKEND", "batched")
                                    .lower() != "legacy")

    def add_point(self):
        self.points.append(Point())
        return self.points[-1]

    def set_batched_renderer(self, enabled: bool) -> None:
        """Switch render paths and discard state that belongs to the old path."""
        enabled = bool(enabled)
        if enabled == self.use_batched_renderer:
            return
        self.use_batched_renderer = enabled
        self.reset_document()

    def add_line(self, point1=(0, 0), point2=(0, 0)):
        self.lines.append(Line())
        line = self.lines[-1]
        line.p1.x = point1[0]
        line.p1.y = point1[1]
        line.p2.x = point2[0]
        line.p2.y = point2[1]
        return line

    def add_Rect(self):
        return Rect(self)

    def add_moving_curve_whole(self, edge):
        self.moving_curves.append(MovingCurveWhole(edge))
        return self.moving_curves[-1]

    def add_moving_curve(self, edge):
        self.moving_curves.append(MovingCurve(edge))
        return self.moving_curves[-1]

    def clear(self) -> None:
        """Drop the transient editor state: previews and what a gesture left.

        This is what a tool calls when it starts or ends a gesture. The
        document's geometry caches are left alone: a gesture that changes
        geometry marks it through the model, and dropping them here would
        rebuild every curve and every GPU batch twice for one edit.
        """
        self.symmetry_preview = []
        self.symmetry_source = []
        self.symmetry_axis = None
        self.points.clear()
        self.lines.clear()
        self.moving_curves.clear()
        self.tool_points.clear()
        self.tool_lines.clear()
        self.tool_polyline = None
        self.id_pass_dirty = True
        self.last_id_view_state = None
        self.last_id_mode_state = None
        self.last_id_state = None

    def reset_document(self) -> None:
        """Drop everything that belongs to the document that is open.

        A file load, an undo and an addon reload replace the wrappers the
        caches hold, so this is the one that clears them. The pick table goes
        with them: it names objects an undo has replaced.
        """
        self.snapshot_source.clear()
        self.plan_builder.clear()
        self.render_adapter.clear()
        self.last_render_plan = None
        self.defer_id_for_transform = False
        self.pick_table = {}
        self.pick_entries = None
        self.pick_of_id = {}
        self.hover_pick = None
        self.hover_pick_uuids = None
        self.hover_object_uuid = None
        self.id_pass_dirty = True
        self.last_id_view_state = None
        self.last_id_mode_state = None
        self.last_id_state = None

    @staticmethod
    def active_tool_id() -> str:
        """The id of the tool the node editor has active, or "" if unknown."""
        try:
            return getattr(bpy.context.workspace.tools.from_space_node(), "idname", "") or ""
        except Exception:
            return ""

    def set_tool_points(self, entries) -> None:
        """Show the points a tool is working with.

        `entries` is a list of ``(pattern, point, kind)``, where the kind picks
        the colour the point is drawn in: ``"hover"`` for what a click would
        take, ``"pivot"`` and ``"target"`` for the points a gesture has taken.
        """
        self.tool_owner = self.active_tool_id()
        self.tool_points = [(pattern.global_uuid,
                             (float(point[0]), float(point[1])), kind)
                            for pattern, point, kind in entries if pattern is not None]

    def set_tool_point(self, pattern, point, kind="hover") -> None:
        """Show one point of a pattern as what the tool would act on."""
        if pattern is None or point is None:
            self.tool_points = []
            return
        self.set_tool_points([(pattern, point, kind)])

    def add_tool_line(self, point1, point2) -> None:
        """Add one view-space segment to the tool's own preview."""
        self.tool_owner = self.active_tool_id()
        line = Line()
        line.set_points(point1, point2)
        self.tool_lines.append(line)

    def clear_tool_preview(self) -> None:
        """Drop everything a tool drew: its points and its lines."""
        self.symmetry_preview = []
        self.tool_points = []
        self.tool_lines.clear()
        self.tool_polyline = None

    def set_tool_polyline(self, points) -> None:
        """Show one polyline as the tool's preview, in view space."""
        self.tool_owner = self.active_tool_id()
        self.tool_polyline = [tuple(point) for point in points]

    @staticmethod
    def get_v2d_cur(region):
        pointer = region.view2d.as_pointer()
        v2d_floats = (ctypes.c_float * 8).from_address(pointer)
        xmin, xmax, ymin, ymax = v2d_floats[4:8]
        return np.array(((xmin, ymin), (xmax, ymax)))

    def draw_offscreen_thumbnail(self, offscreen, region, position='bottom_right', size=600, margin=10):
        """
        在指定区域绘制GPUOffScreen的缩略图

        参数:
        - offscreen: GPUOffScreen对象
        - region: 要绘制的区域
        - size: 缩略图大小（像素）
        - margin: 边距（像素）
        """
        # 获取区域尺寸
        region_width = region.width
        region_height = region.height
        sizex = size
        sizey = sizex / region_width * region_height
        if sizey > size:
            sizey = size
            sizex = sizey / region_height * region_width

        # 计算缩略图位置
        if position == 'bottom_right':
            x0 = region_width - sizex - margin
            y0 = margin
        elif position == 'bottom_left':
            x0 = margin
            y0 = margin
        elif position == 'top_right':
            x0 = region_width - sizex - margin
            y0 = region_height - sizey - margin
        elif position == 'top_left':
            x0 = margin
            y0 = region_height - sizex - margin
        else:
            x0 = region_width - sizey - margin
            y0 = margin

        x1 = x0 + sizex
        y1 = y0 + sizey

        cur = self.get_v2d_cur(region)
        pos = np.array(((x0, y0), (x1, y1)))
        pos = pos / np.array((region.width, region.height)) * (cur[1] - cur[0]) + cur[0]
        (x0, y0), (x1, y1) = pos
        # 创建绘制纹理的着色器
        shader = gpu.shader.from_builtin('IMAGE')

        # 创建矩形批次（使用标准化设备坐标）
        vertices = (
            (x0, y0), (x0, y1),
            (x1, y1), (x1, y0)
        )

        indices = ((0, 1, 2), (0, 2, 3))

        texcoords = (
            (0, 0), (0, 1),
            (1, 1), (1, 0)
        )

        batch = batch_for_shader(
            shader, 'TRIS',
            {
                "pos": vertices,
                "texCoord": texcoords,
            },
            indices=indices,
        )

        # 绑定纹理并绘制
        gpu.state.blend_set('ALPHA')
        shader.bind()
        shader.uniform_sampler("image", offscreen.texture_color)
        batch.draw(shader)
        gpu.state.blend_set('NONE')

    @staticmethod
    def index_to_rgb(i):
        r = ((i >> 24) & 0xFF) / 255.0
        g = ((i >> 16) & 0xFF) / 255.0
        b = ((i >> 8) & 0xFF) / 255.0
        a = (i & 0xFF) / 255.0
        return r, g, b, a

    @staticmethod
    def rgb_to_index(r, g, b, a):
        r = int(round(r * 255.0))
        g = int(round(g * 255.0))
        b = int(round(b * 255.0))
        a = int(round(a * 255.0))
        u = ((r << 24) | (g << 16) | (b << 8) | a)
        return ctypes.c_int32(u).value

    def picked_pattern(self):
        """The pattern under the pointer, or None.

        A tool that has to know which member of a chain the pointer is over asks
        here, and the answer is what the id pass drew - a pattern and one of its
        elements are one pair there. Nothing asks an element which pattern it
        belongs to: an edge is shared by the whole chain, so that question has
        no single answer.
        """
        pick = self.hover_pick
        return pick[0] if pick is not None else None

    def draw_edge_for_pick(self, pattern, edge, renderer, width=10.0):
        """Draw one edge for one pattern, with the id that pattern gave the pair.

        An edge is drawn once per member of its chain, each with that member's
        transform and its own id, so the pointer reads back the member it is
        over instead of whichever member happened to be drawn last.
        """
        own = pattern.pick_id("edge", edge)
        self.pick_of_id[own] = (pattern, "edge", edge.global_uuid)
        renderer.draw(self.index_to_rgb(own), width, draw_id=True, pattern=pattern)

    def pointed_side(self):
        """The half the pointer was over when the pass last read the frame.

        Reading a half's ends costs an outline walk each, and the pass runs on
        every gizmo draw, so only the half the pointer is on is given ends to
        point at. The read that finds an end is the next pass's: pointing at a
        half answers the half, and the ends appear under the pointer from there.
        """
        pick = self.hover_pick
        if pick is None or not isinstance(pick[2], SewingOneSide):
            return None
        return pick[2]

    def draw_sewing_for_pick(self, sewing, points_renderer, pointed=None):
        """Draw one seam's halves, with ids of their own, and `pointed` ends.

        A half is the pair of its side and the pattern that side was made on, so
        it is registered the way an edge is: the pointer then answers with that
        pattern, never with a member of the chain the side merely runs along. The
        ends of `pointed` are registered as points and drawn after the lines - a
        pick reads back the last thing drawn at a pixel - so a pointer on an end
        answers "sewing_start" or "sewing_end", and a pointer anywhere else on a
        half answers "sewing_side".
        """
        renderer = sewing.renderer
        side_ids = []
        for side in (sewing.side1, sewing.side2):
            pattern = side.pattern
            if pattern is None:
                # A side whose pattern is gone is not on screen at all; the seam
                # is what the editor drops, and this only keeps the frame alive.
                side_ids.append(None)
                continue
            # A side is registered the first time it is asked for its own data,
            # and the pass both keys an id on its uuid and hands it back through
            # the identity map: do it before either, so a frame that draws before
            # the seam has been updated still resolves.
            side.get_temp_data()
            own = pattern.pick_id("sewing_side", side)
            self.pick_of_id[own] = (pattern, "sewing_side", side.global_uuid)
            side_ids.append(own)
            if pointed is not None and pointed.global_uuid == side.global_uuid:
                self.add_sewing_end_points(pattern, side, points_renderer)
        if renderer is not None:
            renderer.draw_id(side_ids[0], side_ids[1])

    def add_sewing_end_points(self, pattern, side, points_renderer) -> None:
        """Register and draw the ends of every run this side is drawn as.

        A side holds one or more drawn runs now, so this is every run's two ends.
        They share the side's own "start" and "end" ids - the pointer only has to
        say which end of the side it is on, and the edit tool reads the run the
        press landed on back from the place under the pointer.
        """
        try:
            runs = sewing_geometry.side_runs(side)
        except ValueError:
            # A side whose spans name edges that are gone has no ends to point at.
            return
        for _span, run, start, travel in runs:  # loop: one run of the side per step
            for kind, distance in (("sewing_start", start),
                                   ("sewing_end", start + travel)):
                # loop: the two ends of one run
                try:
                    _edge, _pos, point = sewing_geometry.run_place(run, distance)
                except ValueError:
                    continue
                own = pattern.pick_id(kind, side)
                self.pick_of_id[own] = (pattern, kind, side.global_uuid)
                points_renderer.add_point(pattern, point, self.index_to_rgb(own))

    def resolve(self, index):
        """What the last id pass drew at one id: (pattern, kind, element).

        None when the id is not one this pass drew - the field behind a pattern,
        or a value left over from an older pass.
        """
        entry = self.pick_of_id.get(index)
        if entry is None:
            return None
        pattern, kind, element_uuid = entry
        element = global_data.get_obj_by_uuid(element_uuid, False)
        if element is None:
            return None
        return pattern, kind, element

    def retire_dead_hover(self, qmyi) -> None:
        """Forget a hover whose object is gone.

        Deleting an element frees the memory its wrapper points at, and the
        next read of that wrapper takes Blender down from C. The identity map
        is the one place that says an element is gone without touching it, so
        the hover is dropped from there before anything reads the wrapper.
        """
        if self.hover_pick is not None:
            uuids = self.hover_pick_uuids
            if (uuids is None or uuids[0] not in global_data.uuid2obj
                    or uuids[1] not in global_data.uuid2obj):
                self.hover_pick = None
                self.hover_pick_uuids = None
        else:
            self.hover_pick_uuids = None
        if (self.hover_object_uuid is not None
                and self.hover_object_uuid not in global_data.uuid2obj):
            qmyi.set_hover_object(None)
            self.hover_object_uuid = None

    def refresh_pick(self, context, location=None):
        """Read what the last ID pass drew under the pointer, and hover it.

        This never draws. The pass belongs to the window's own draw callback:
        drawn anywhere else it is taken through whatever projection that context
        happens to hold, and every id in the buffer then lands somewhere else on
        screen - which is what a click that redrew the pass for itself picked up.
        A pick therefore reads the buffer the last frame drew, which is also what
        it did before the pass could be skipped.
        """
        previous_location = self.mouse_location
        previous_pick = self.hover_pick
        if location is not None:
            self.mouse_location = location
        qmyi = context.scene.qmyi
        self.retire_dead_hover(qmyi)
        id_texture = self.id_texture
        if self.defer_id_for_transform:
            self.hover_pick = None
            self.hover_pick_uuids = None
            self.hover_object_uuid = None
            qmyi.set_hover_object(None)
            return None
        if id_texture is None or self.mouse_location is None:
            return None
        mouse_x = int(round(self.mouse_location[0]))
        mouse_y = int(round(self.mouse_location[1]))
        if not (0 <= mouse_x < id_texture.width and 0 <= mouse_y < id_texture.height):
            qmyi.set_hover_object(None)
            self.hover_pick = None
            return None
        with id_texture.bind():
            framebuffer = gpu.state.active_framebuffer_get()
            buffer = framebuffer.read_color(mouse_x, mouse_y, 1, 1, 4, 0, "FLOAT")
        uuid = self.rgb_to_index(*buffer[0][0])
        obj = None
        if uuid not in (-1, 0, 255):
            picked = self.resolve(uuid)
            if picked is not None:
                pattern, kind, obj = picked
                self.hover_pick = (pattern, kind, obj)
                self.hover_pick_uuids = (int(pattern.global_uuid),
                                         int(obj.global_uuid))
            else:
                obj = global_data.get_obj_by_uuid(uuid, False)
                self.hover_pick = None
                self.hover_pick_uuids = None
        else:
            self.hover_pick = None
            self.hover_pick_uuids = None
        old_hover = qmyi.hover_object
        if old_hover != obj:
            qmyi.set_hover_object(obj)
            self.hover_object_uuid = (None if obj is None
                                      else int(obj.global_uuid))
            if context.area is not None:
                context.area.tag_redraw()
        elif qmyi.edit_mode == "SEWING" and qmyi.edit_sub_mode == "ADD_SEWING1":
            if (previous_pick != self.hover_pick
                    or self.sewing_direction_changed(context, previous_location)):
                if context.area is not None:
                    context.area.tag_redraw()
        if (previous_pick != self.hover_pick
                and qmyi.edit_mode == "SEWING" and qmyi.edit_sub_mode != "ADD_SEWING1"):
            # Only this mode draws what the pointer is over: the ends of the half
            # under it have to be drawn before they can be picked. Every other
            # mode's pass is the same whatever the pointer is over, so a hover
            # there must not cost a pass.
            self.id_pass_dirty = True
            if context.area is not None:
                context.area.tag_redraw()
        return obj

    uniform_color_shader = None

    @staticmethod
    def _id_view_state(context):
        view2d = getattr(context.region, "view2d", None)
        if view2d is None:
            return None
        try:
            width = context.region.width
            height = context.region.height
            lower = view2d.region_to_view(0, 0)
            upper = view2d.region_to_view(width, height)
            return (round(float(lower[0]), 5), round(float(lower[1]), 5),
                    round(float(upper[0]), 5), round(float(upper[1]), 5))
        except Exception:
            return None

    def _id_state(self, node_tree, qmyi, width, height, view_state):
        """Everything the ID pass draws that a redraw could have changed.

        The buffer is in screen space, so this is the state a pick reads
        against: the region, the view, the mode, and what the pass draws - the
        patterns with the transforms it draws them through, the seams, and the
        half whose ends it points at. A geometry edit and a selection are
        carried by `id_pass_dirty`, which `draw` sets before it clears the flags
        this would otherwise read, and which every write of `is_selected` sets.
        """
        parts = [width, height, qmyi.edit_mode, qmyi.edit_sub_mode, view_state]
        if node_tree is not None:
            patterns = node_tree.patterns
            parts.append(len(patterns))
            for pattern in patterns:
                parts.append(int(pattern.global_uuid))
                parts.append(bool(pattern.need_render_update))
                parts.append(tuple(round(float(value), 6) for value in pattern.anchor))
                parts.append(round(float(pattern.rotation), 9))
                parts.append(bool(pattern.is_mirror))
            if qmyi.edit_mode == "SEWING":
                sewings = node_tree.sewings
                parts.append(len(sewings))
                for sewing in sewings:
                    parts.append(int(sewing.global_uuid))
                    parts.append(bool(sewing.need_render_update))
                    parts.append(int(sewing.render_revision))
                pick = self.hover_pick
                parts.append(None if pick is None else
                             (int(pick[0].global_uuid), pick[1], int(pick[2].global_uuid)))
        return tuple(parts)

    def draw_id(self, context, force=False):
        region = context.region
        width, height = region.width, region.height
        node_tree = get_active_node_tree(context)
        qmyi = context.scene.qmyi
        self.retire_dead_hover(qmyi)
        view_state = self._id_view_state(context)
        mode_state = (qmyi.edit_mode, qmyi.edit_sub_mode)
        state = self._id_state(node_tree, qmyi, width, height, view_state)
        size_changed = (self.region_width != width or self.region_height != height
                        or self.id_texture is None)
        # One pass, one table: what a pick reads back is what this pass drew, so
        # the pass is left out only when nothing it draws has changed. The buffer
        # is in screen space, so a view that moved needs its pass at once: a pass
        # held back hands the next pick the buffer of a view that is gone, and
        # every id in it then lands on another element.
        if (not force and not size_changed and not self.id_pass_dirty
                and state == self.last_id_state):
            return
        self.pick_of_id = {}
        if size_changed:
            self.region_width = width
            self.region_height = height
            # Borrowed, not owned: see ``_SESSION_OFFSCREENS``.
            self.id_texture = session_offscreen(width, height)
        if self.use_batched_renderer:
            self._draw_batched_id(context, node_tree, qmyi, state, view_state,
                                  mode_state)
            return
        with self.id_texture.bind():
            fb = gpu.state.active_framebuffer_get()
            fb.clear(color=(0.0, 0.0, 0.0, 1.0))
            shader = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')

            shader.bind()
            gpu.state.point_size_set(15.0)
            gpu.state.blend_set("NONE")
            if node_tree is not None:
                patterns = node_tree.patterns
                points_renderer = MultiColorPointsRenderer()
                for p in patterns:
                    p: Pattern
                    if p.need_render_update:
                        # The pass needs the lines as they are to draw their
                        # ids; the flag stays set, because the draw that follows
                        # rebuilds the points and the spline points as well.
                        # Clearing it here left those two stale until the next
                        # unrelated edit.
                        p.update_render_line()
                    if qmyi.edit_mode == "PATTERN":
                        if p.mesh_renderer is not None:
                            p.mesh_renderer.draw_fill_mesh(self.index_to_rgb(p.global_uuid), True)
                    elif qmyi.edit_mode == "EDGE":
                        # One matrix for the whole pattern: every point of it is
                        # taken through the same transform, and asking for it
                        # per point was a third of this pass.
                        matrix = p.calc_matrix()
                        edges = [*p.edges, *(e for il in p.internal_lines for e in il.edges)]
                        for e in edges:
                            e: Edge2D
                            if e.renderer is None:
                                e.need_update_points = True
                                e.update()
                            self.draw_edge_for_pick(p, e, e.renderer, 10.)
                            if handles_visible(e):
                                handle_ids = []
                                for slot, (kind, handle_type) in enumerate(
                                        (("handle1", e.handle1_type),
                                         ("handle2", e.handle2_type))):
                                    if handle_type == "VECTOR":
                                        handle_ids.append(None)
                                        continue
                                    handle = e.handle1 if slot == 0 else e.handle2
                                    own = p.pick_id(kind, handle)
                                    self.pick_of_id[own] = (p, kind, handle.global_uuid)
                                    handle_ids.append(own)
                                e.renderer.draw_handles(
                                    self.index_to_rgb(handle_ids[0] if handle_ids[0]
                                                      is not None else e.global_uuid),
                                    10., draw_id=True, pattern=p,
                                    handle_ids=tuple(handle_ids))
                            for sp in e.spline_points:
                                sp.get_temp_data()
                                own = p.pick_id("spline_point", sp)
                                self.pick_of_id[own] = (p, "spline_point", sp.global_uuid)
                                points_renderer.add_point(p, sp, self.index_to_rgb(own), matrix=matrix)

                        for v in p.vertices:
                            v: Vertex2D
                            v.get_temp_data()
                            own = p.pick_id("vertex", v)
                            self.pick_of_id[own] = (p, "vertex", v.global_uuid)
                            points_renderer.add_point(p, v, self.index_to_rgb(own), matrix=matrix)
                    elif qmyi.edit_mode == "SEWING" and qmyi.edit_sub_mode == "ADD_SEWING1":
                        edges = [*p.edges, *(e for il in p.internal_lines for e in il.edges)]
                        for e in edges:
                            self.draw_edge_for_pick(p, e, e.renderer, 10.)
                # Seams belong to the project. Draw them once after all outlines are current.
                if qmyi.edit_mode == "SEWING" and qmyi.edit_sub_mode != "ADD_SEWING1":
                    gpu.state.line_width_set(10.0)
                    pointed = self.pointed_side()
                    for s in node_tree.sewings:
                        self.draw_sewing_for_pick(s, points_renderer, pointed)
                points_renderer.draw(15.0, draw_id=True)
        self.id_pass_dirty = False
        self.last_id_state = state
        self.last_id_pass_time = time.perf_counter()
        self.last_id_view_state = view_state
        self.last_id_mode_state = mode_state

    def _draw_batched_id(self, context, project, qmyi, state, view_state,
                         mode_state) -> None:
        """Render the neutral pick plan into this region's ID framebuffer."""
        if self.defer_id_for_transform:
            self.id_pass_dirty = True
            return
        pointed = None
        if self.hover_pick is not None and isinstance(self.hover_pick[2], SewingOneSide):
            pointed = int(self.hover_pick[2].global_uuid)
        snapshot = self.snapshot_source.snapshot(project, qmyi, pointed,
                                                 self.symmetry_axis is None)
        plan = self.plan_builder.build(snapshot)
        self.last_render_plan = plan
        if plan.pick.entries is not self.pick_entries:
            # What a pick reads back is what this pass drew. The table is
            # rebuilt only when the pass drew something new: a view change
            # redraws the same entries, and resolving thousands of them again
            # on every pan is what a pick cannot afford.
            table = {}
            for pick_id, entry in enumerate(plan.pick.entries):
                if entry is None:
                    continue
                pattern = global_data.get_obj_by_uuid(entry.pattern_uuid, False)
                element = global_data.get_obj_by_uuid(entry.element_uuid, False)
                if pattern is not None and element is not None:
                    table[pick_id] = (pattern, entry.kind,
                                      int(element.global_uuid))
            self.pick_table = table
            self.pick_entries = plan.pick.entries
        self.pick_of_id = self.pick_table
        screen_framebuffer = gpu.state.active_framebuffer_get()
        try:
            with self.id_texture.bind():
                framebuffer = gpu.state.active_framebuffer_get()
                framebuffer.clear(color=(0.0, 0.0, 0.0, 1.0))
                self.render_adapter.draw(context, plan, id_pass=True)
        finally:
            screen_framebuffer.bind()
            gpu.state.blend_set("ALPHA")
            gpu.state.line_width_set(1.0)
            gpu.state.point_size_set(1.0)
        self.id_pass_dirty = False
        self.last_id_state = state
        self.last_id_pass_time = time.perf_counter()
        self.last_id_view_state = view_state
        self.last_id_mode_state = mode_state
        self.defer_id_for_transform = False

    def draw_sewing_points(self, shader, project) -> None:
        """Draw the points of every chain a half can be snapped to.

        A dragged end snaps to the points of the chain its half runs on, so they
        are shown while a half is being edited: they are where a drag will land.
        They are drawn in the window's own pass and not in the id pass, and a
        pointer only ever picks what that pass drew - so a point here is seen and
        never taken, which is what makes it a reading aid rather than a target.
        """
        gpu.state.point_size_set(SEWING_POINT_SIZE)
        shader.uniform_float("color", SEWING_POINT_COLOR)
        gpu.matrix.push()
        try:
            for pattern in project.patterns:  # loop: one member of a chain per step
                chains = [pattern.sketch, *pattern.internal_lines]
                points = [tuple(point) for chain in chains if chain is not None
                          for point in sewing_geometry.run_points(chain)]
                if not points:
                    continue
                # Every member draws its own chain, in its own place.
                gpu.matrix.load_matrix(pattern.calc_matrix())
                batch_for_shader(shader, 'POINTS', {"pos": points}).draw(shader)
        finally:
            gpu.matrix.pop()

    def sewing_direction_changed(self, context, previous_location):
        """Check for a change of end while the pointer stays on the second edge."""
        if previous_location is None or previous_location == self.mouse_location:
            return False
        edge = context.scene.qmyi.hover_object
        if not isinstance(edge, Edge2D):
            return False
        project = get_active_node_tree(context)
        if project is None or project.selected_sewing_edge1 is None:
            return False
        pattern = self.picked_pattern() or owner_pattern(edge)
        if pattern is None:
            return False

        def first_half(location):
            point = pattern.view_to_pattern_pos(region2view_coord(context, location))
            return edge_click_fraction(edge, point) < 0.5

        return first_half(previous_location) != first_half(self.mouse_location)

    def draw_sewing_direction_preview(self, context, project):
        """Show which ends would be stitched while the second edge is hovered.

        Only the two end connectors, computed with the same rule the created
        sewing is drawn with: a half-segment's polyline starts at the end its
        click chose, and the connectors join the two halves' starts and their
        two ends. That is what makes the preview show the sewing's direction.
        """
        shader = self.uniform_color_shader
        edge1 = project.selected_sewing_edge1
        hover = context.scene.qmyi.hover_object
        if shader is None or edge1 is None or not isinstance(hover, Edge2D):
            return
        if self.mouse_location is None:
            return
        point1 = project.selected_sewing_point1
        if point1 is None:
            return
        # The first side named its pattern when it was clicked; the second side is
        # the one under the pointer, which the id pass is the only thing that can
        # say - the edge is shared by the whole chain.
        pattern1 = project.selected_sewing_pattern1 or owner_pattern(edge1)
        pattern2 = self.picked_pattern() or owner_pattern(hover)
        if pattern1 is None or pattern2 is None:
            return
        if (hover.global_uuid == edge1.global_uuid
                and pattern1.global_uuid == pattern2.global_uuid):
            # The pointer is back on the edge the first click chose, on the same
            # member: that is not a second side, so there is nothing to join.
            # The same edge of *another* member is a seam - two instances sewn
            # to each other along the one edge they share - and it is drawn.
            return
        point2 = pattern2.view_to_pattern_pos(region2view_coord(context, self.mouse_location))
        first_half, second_half = sewing_half_directions(edge1, point1, hover, point2)
        start1, end1 = first_half[0], first_half[1]
        start2, end2 = second_half[0], second_half[1]
        positions = [
            pattern1.pattern_to_view_pos(edge_point_at(edge1, start1)),
            pattern2.pattern_to_view_pos(edge_point_at(hover, start2)),
            pattern1.pattern_to_view_pos(edge_point_at(edge1, end1)),
            pattern2.pattern_to_view_pos(edge_point_at(hover, end2)),
        ]
        shader.bind()
        gpu.state.blend_set("ALPHA")
        gpu.state.line_width_set(1.5)
        shader.uniform_float("color", (0.2, 0.8, 0.8, 1.0))
        batch_for_shader(shader, 'LINES', {"pos": positions}).draw(shader)

    def draw_hover(self, qmyi):
        """Highlight the object under the pointer."""
        shader = self.uniform_color_shader
        # Whether the object is still there is settled by retire_dead_hover at
        # the top of the frame, from the identity map. Asking the object for its
        # index here cost a path_from_id() on every frame and could not have
        # caught the case it was written for: a freed wrapper takes Blender
        # down from C, where no exception reaches Python.
        hover_object = qmyi.hover_object
        if hover_object is not None and hover_object.global_uuid != -1:
            gpu.matrix.push()
            # The pop must happen on every exit: an unbalanced push leaves
            # Blender's GPU matrix stack broken for the rest of the frame, and
            # the next consumer - Blender's own gizmo drawing - then reads a
            # null matrix and takes the process down (crash in
            # gizmo_axis_draw -> GPU_matrix_translate_3f -> translate_m4).
            try:
                obj = qmyi.hover_object
                if isinstance(obj, Pattern) and qmyi.edit_mode != "PATTERN":
                    return
                if isinstance(obj, Vertex2D) and qmyi.edit_mode != "EDGE":
                    return
                if isinstance(obj, Edge2D) and qmyi.edit_mode == "PATTERN":
                    return
                if isinstance(obj, SewingOneSide):
                    if qmyi.edit_mode != "SEWING":
                        return
                    # A seam under the pointer: drawn again, thicker, so the seam a
                    # click or a drag would take is visible before it is taken. The
                    # seam draws both of its halves itself, each in the space of the
                    # pattern it was made on, so what is loaded here is an identity
                    # matrix - the halves bring their own.
                    seam = obj.sewing
                    if seam is not None and seam.renderer is not None:
                        gpu.matrix.load_matrix(create_2d_matrix())
                        gpu.state.line_width_set(20.)
                        seam.renderer.draw(dashed_line=bool(obj.is_selected))
                    return
                # offset = [0., 0.]
                # The pattern the pointer is over: the id pass recorded which
                # member drew it, which the element itself cannot say - an edge
                # is shared by its whole chain.
                p = self.picked_pattern()
                if p is None:
                    if hasattr(obj, 'anchor'):
                        # A pattern is drawn in its own space.
                        # offset = obj.anchor
                        p = obj
                    else:
                        # A geometry element is drawn in the space of the pattern
                        # that owns the Sketch it lives in.
                        p = owner_pattern(obj)
                if p is None:
                    return
                # gpu.matrix.translate((offset[0], offset[1], 0.0))
                gpu.matrix.load_matrix(p.calc_matrix())
                if isinstance(obj, Edge2D):
                    gpu.state.point_size_set(5.0)
                    # console.info("edge", obj)
                    # obj.renderer.draw((1, 1, 1, 1), 10)
                    shader.uniform_float("color", (1, 1, 1, 1))
                    render_points = []
                    if obj.render_points is None:
                        console.debug("hover edge has no render points: ", obj)
                        return
                    # raise Exception(obj.get_temp_data(), global_data.temp_data)
                    render_points.extend(obj.render_points)
                    line_batch = batch_for_shader(
                        shader, 'LINE_STRIP',
                        {"pos": render_points},
                    )
                    line_batch.draw(shader)
                elif isinstance(obj, Vertex2D):
                    v: Vertex2D = obj
                    shader.uniform_float("color", (1, 1, 1, 1))
                    gpu.state.point_size_set(10.0)
                    point_batch = batch_for_shader(
                        shader, 'POINTS',
                        {"pos": [v.co, v.co]},
                    )
                    point_batch.draw(shader)
                elif isinstance(obj, Pattern):
                    p: Pattern = obj
                    line_batch = batch_for_shader(
                        shader, 'LINE_LOOP',
                        {"pos": p.render_points},
                    )
                    gpu.state.blend_set("ALPHA")
                    line_color = (0.8, 0.8, 0.8, 1)
                    gpu.state.line_width_set(3.0)
                    shader.uniform_float("color", line_color)
                    line_batch.draw(shader)
                # console.info("hover",obj)
            finally:
                gpu.matrix.pop()

    def _draw_batched_mesh_fills(self, project, qmyi) -> None:
        """Keep mesh fills in their existing renderer during the migration."""
        display_mode = qmyi.pattern_display_mode
        if display_mode == "SOLID":
            return
        in_pattern_mode = qmyi.edit_mode == "PATTERN"
        for pattern in project.patterns:  # one mesh fill source per pattern
            if not pattern.initialized:
                pattern.initialize()
                pattern.initialized = True
            if pattern.mesh_renderer is None:
                continue
            if pattern.mesh_renderer.obj != pattern.mesh_object:
                pattern.mesh_renderer.start_rendering(pattern.mesh_object)
            is_selected = in_pattern_mode and pattern.is_selected
            if display_mode == "MESH":
                pattern.mesh_renderer.draw_mesh_lines(is_selected)
            elif display_mode in ("STRESS", "DEBUG"):
                if not pattern.mesh_renderer.draw_fill_mesh_vertex_colors(display_mode):
                    pattern.mesh_renderer.draw_fill_mesh(fabric_fill_color(pattern))

    def _draw_batched_dynamic_overlays(self, context, project, qmyi) -> None:
        """Draw small transient previews that are not part of the cached plan."""
        if self.uniform_color_shader is None:
            self.uniform_color_shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        shader = self.uniform_color_shader
        if self.lines:
            coords = []
            for line in self.lines:  # one transient segment per tool entry
                coords.extend((line.p1, line.p2))
            shader.bind()
            shader.uniform_float("color", (0.2, 0.8, 0.2, 0.8))
            batch_for_shader(shader, "LINES", {"pos": coords}).draw(shader)

        if qmyi.edit_mode == "SEWING":
            self.draw_sewing_points(shader, project)
            if qmyi.edit_sub_mode == "ADD_SEWING1":
                # The edge the first click was made on stays highlighted: the
                # member it was clicked on, not the chain's owner.
                edge = project.selected_sewing_edge1
                if edge is not None and edge.renderer is not None:
                    edge.renderer.draw(color=(0.2, 0.8, 0.8, 1), thickness=10.0,
                                       pattern=project.selected_sewing_pattern1)
                self.draw_sewing_direction_preview(context, project)

        if qmyi.edit_mode == "EDGE" and qmyi.edit_sub_mode in ("ADD_VERTEX", "ADD_SPLINE_POINT"):
            if project.nearest_point is not None and project.nearest_pattern is not None:
                nearest = PointsRenderer()
                nearest.add_point(project.patterns[project.nearest_pattern],
                                  project.nearest_point)
                nearest.draw(TOOL_POINT_COLOR, 12.0)

        if self.tool_polyline and len(self.tool_polyline) > 1:
            shader.bind()
            gpu.state.blend_set("ALPHA")
            shader.uniform_float("color", TOOL_LINE_COLOR)
            gpu.state.line_width_set(2.5)
            batch_for_shader(shader, "LINE_STRIP", {"pos": self.tool_polyline}).draw(shader)

        if self.tool_lines:
            coords = []
            for line in self.tool_lines:  # one transient segment per tool entry
                coords.extend((line.p1, line.p2))
            shader.bind()
            shader.uniform_float("color", TOOL_LINE_COLOR)
            gpu.state.line_width_set(2.5)
            batch_for_shader(shader, "LINES", {"pos": coords}).draw(shader)

        if self.tool_points:
            for kind, color, size in (("hover", TOOL_POINT_COLOR, 12.0),
                                      ("pivot", TOOL_PIVOT_COLOR, 16.0),
                                      ("target", TOOL_TARGET_COLOR, 16.0)):
                chosen = [(uuid_value, point) for uuid_value, point, point_kind
                          in self.tool_points if point_kind == kind]
                if not chosen:
                    continue
                renderer = PointsRenderer()
                for uuid_value, point in chosen:  # one transient point per tool entry
                    pattern = global_data.get_obj_by_uuid(uuid_value, check_uuid=False)
                    if pattern is not None:
                        renderer.add_point(pattern, point)
                renderer.draw(color, size)

        for moving_curve in self.moving_curves:
            moving_curve.renderer.draw_instances(
                (1, 1, 0, 1), 7, handles=True, handle_color=(0, 1, 0, 1))

        if self.symmetry_axis is not None or self.symmetry_preview:
            shader.bind()
            gpu.state.line_width_set(2.0)
            if self.symmetry_axis is not None:
                shader.uniform_float("color", (0.12, 0.85, 0.95, 1.0))
                batch_for_shader(shader, "LINES", {"pos": self.symmetry_axis}).draw(shader)
            shader.uniform_float("color", TOOL_LINE_COLOR)
            for path in self.symmetry_preview:  # one transient path per preview
                batch_for_shader(shader, "LINE_STRIP", {"pos": path}).draw(shader)
            if self.symmetry_source:
                shader.uniform_float("color", (0.12, 1.0, 0.38, 1.0))
                for path in self.symmetry_source:  # one transient source per preview
                    batch_for_shader(shader, "LINE_STRIP", {"pos": path}).draw(shader)
            gpu.state.line_width_set(1.0)

    def _draw_batched(self, context, project, qmyi) -> None:
        """Draw the neutral cached plan and the remaining dynamic overlays."""
        pointed = None
        if self.hover_pick is not None and isinstance(self.hover_pick[2], SewingOneSide):
            pointed = int(self.hover_pick[2].global_uuid)
        snapshot = self.snapshot_source.snapshot(project, qmyi, pointed,
                                                 self.symmetry_axis is None)
        # The mesh and stress fills are the background of the editor, so they
        # go down before the plan draws an outline over them.
        self._draw_batched_mesh_fills(project, qmyi)
        if (snapshot.transform_dirty_pattern_uuids
                and not snapshot.geometry_dirty_pattern_uuids):
            static_plan, dynamic_plan = self.plan_builder.build_transform_split(snapshot)
            self.last_render_plan = dynamic_plan
            self.render_adapter.draw_plans(
                context, (static_plan, dynamic_plan), id_pass=False)
            self.defer_id_for_transform = True
        else:
            plan = self.plan_builder.build(snapshot)
            self.last_render_plan = plan
            self.render_adapter.draw(context, plan, id_pass=False)
            self.defer_id_for_transform = False
        self._draw_batched_dynamic_overlays(context, project, qmyi)

    def draw(self, context):
        project: QianyiProject = get_active_node_tree(context)
        if project is None:
            return
        start_time = time.time()
        draw_start_time = start_time
        qmyi = context.scene.qmyi
        self.retire_dead_hover(qmyi)

        if self.tool_points or self.tool_lines or self.tool_polyline:
            active = self.active_tool_id()
            if active and self.tool_owner and active != self.tool_owner:
                # The preview on screen was drawn by a tool the editor no longer
                # has active: the tool that made it is not the one being used, so
                # nothing would ever replace or clear it.
                self.clear_tool_preview()

        if self.uniform_color_shader is None:
            self.uniform_color_shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        shader = self.uniform_color_shader
        if len(self.lines) > 0:
            coords = []
            for line in self.lines:
                coords.append(line.p1)
                coords.append(line.p2)

            # bpy.context.workspace.status_text_set(f"{len(self.lines)}{ coords}")
            rect_batch = batch_for_shader(
                shader, 'LINES',
                {"pos": coords}
            )

            shader.bind()
            shader.uniform_float("color", (0.2, 0.8, 0.2, 0.8))
            gpu.state.line_width_set(3.0)
            rect_batch.draw(shader)

        patterns = project.patterns
        # The ID pass reads the same flags this draw is about to clear, so what
        # it would have seen is taken here and handed to it. Only the mode that
        # draws seams looks at them: a seam's flag is set from the moment it
        # exists and is only cleared by the update this draw makes in SEWING, so
        # reading it in any other mode marked the pass dirty on every redraw.
        if any(pattern.need_render_update for pattern in patterns):
            self.id_pass_dirty = True
        elif (qmyi.edit_mode == "SEWING"
                and any(sewing.need_render_update for sewing in project.sewings)):
            self.id_pass_dirty = True
        # The silhouette is the background of the pattern window, so it is drawn
        # before anything the patterns draw.
        if global_data.renderers_enabled:
            if self.silhouette_guide is None:
                self.silhouette_guide = SilhouetteGuide()
            self.silhouette_guide.draw(context, project)
        for p in patterns:
            if global_data.get_obj_by_uuid(p.global_uuid) is None:
                console.warning(f'{p} is invalid, refreshing...')
                project.refresh_patterns()
                break

        if self.use_batched_renderer:
            self._draw_batched(context, project, qmyi)
            self.last_edit_mode = qmyi.edit_mode
            self.draw_hover(qmyi)
            self.draw_id(context)
            _publish_frame_time(time.time() - draw_start_time)
            return
        # console.info("-------------------")
        # for p in project.patterns:

        # console.info(f"temp lines: {(time.time() - start_time) * 1000}")
        # start_time = time.time()

        display_mode = qmyi.pattern_display_mode
        in_pattern_mode = qmyi.edit_mode == "PATTERN"

        shader.bind()
        gpu.state.line_width_set(1.0)
        for p in patterns:
            if not p.initialized:
                p.initialize()
            if p.need_render_update:
                p.update_render_line()
                p.update_render_vertex()
                p.update_render_spline_point()
                p.need_render_update = False
                # p.line_renderer = PatternRenderer(p)
                # p.mesh_renderer = MeshRenderer(p)
            # if p.line_renderer is None:
            #     p.line_renderer = PatternRenderer(p)
            # if p.mesh_renderer is None and p.mesh_object is not None:
            #     p.mesh_renderer = MeshRenderer(p)
            if p.mesh_renderer is not None:
                if p.mesh_renderer.obj != p.mesh_object:
                    p.mesh_renderer.start_rendering(p.mesh_object)
                is_selected = in_pattern_mode and p.is_selected
                # The display mode only chooses what is drawn: no branch here
                # resamples a pattern, rebuilds a mesh or touches a sewing.
                if display_mode == 'MESH':
                    p.mesh_renderer.draw_mesh_lines(is_selected)
                elif display_mode in ('SOLID', 'STRESS', 'DEBUG'):
                    # Stress and debug need an applied frame; without one the
                    # pattern keeps the solid fill and the header says why.
                    if display_mode == 'SOLID' or not p.mesh_renderer.draw_fill_mesh_vertex_colors(display_mode):
                        p.mesh_renderer.draw_fill_mesh(fabric_fill_color(p))

            gpu.state.blend_set("ALPHA")
            color = (0.2, 0.2, 0.8, 1)
            line_color = (*color[:3], color[3] * 0.8)
            # An outline that crosses itself cannot become a sound mesh: the
            # sampler drops the triangles it cannot validate, so the pattern is
            # drawn in red and the crossing is marked until it is fixed.
            outline_color = INVALID_PATTERN_COLOR if p.is_invalid else line_color
            shader.uniform_float("color", outline_color)
            p.line_renderer.draw_edges(color=outline_color)
            if p.sketch.symmetry_axis != 'OFF' and self.symmetry_axis is None and len(p.render_points):
                # The axis is in Sketch space. Use cached draw points, never mesh samples.
                axis = np.stack((np.min(p.render_points, axis=0), np.max(p.render_points, axis=0)))
                axis[:, 1 if p.sketch.symmetry_axis == 'X' else 0] = p.sketch.symmetry_offset
                shader.bind()
                shader.uniform_float("color", (0.12, 0.85, 0.95, 0.82))
                pts = np.ascontiguousarray(p.view_points(axis), dtype=np.float32)
                batch_for_shader(shader, 'LINES', {"pos": pts}).draw(shader)
            if p.is_invalid and p.invalid_point is not None:
                p.line_renderer.draw_invalid_marker(p.invalid_point)
            for il in p.internal_lines:
                # Each member draws the one shared line, with its own transform:
                # the line belongs to the Sketch, so a copy shows it too.
                il.renderer.draw_edges(color=line_color, pattern=p)
            if in_pattern_mode and p.is_selected:
                p.line_renderer.draw_edges(color=SELECTED_PATTERN_COLOR,
                                           thickness=SELECTED_PATTERN_LINE_WIDTH)
                # The next pattern draws its own lines; leave the width as the
                # loop set it.
                gpu.state.line_width_set(1.0)
            if qmyi.show_grain_dir:
                p.line_renderer.draw_grain_dir()

            if qmyi.edit_mode == "EDGE":
                gpu.state.point_size_set(8.0)

                p.line_renderer.draw_vertices(color=(0.6, 0.6, 0.2, 1))
                for il in p.internal_lines:
                    il.renderer.draw_spline_points(pattern=p)
                # for e in p.edges:
                #     e: Edge2D
                #     if e.renderer is None:
                #         e.need_update_points = True
                #         e.update()
                #     e.renderer.draw( (1,1,0,1), 10.)

        # console.info(f"main: {(time.time() - start_time) * 1000}")
        # start_time = time.time()

        # Selection survives a mode switch, but only the active mode draws it.
        in_edge_mode = qmyi.edit_mode == "EDGE"
        points_renderer = PointsRenderer()
        if in_edge_mode:
            members_of = {}
            for pattern in project.patterns:  # One transform per Sketch member.
                if pattern.sketch_uuid != -1:
                    members_of.setdefault(int(pattern.sketch_uuid), []).append(pattern)
            # One pair of handles per edge and member, however many of that
            # edge's points are selected: a selection of a bunch of points used
            # to draw the same handles once per point.
            drawn_handles = set()
            for obj in project.get_selected_objects_by_mode("EDGE", strict=False):
                owner = owner_pattern(obj)
                if owner is None:
                    continue
                # The parent is the same for every member of the chain, so it is
                # asked for once here and not once per member.
                parent = obj.get_parent() if isinstance(obj, Vertex2D) else None
                for member in members_of.get(int(owner.sketch_uuid), ()):
                    if isinstance(obj, Edge2D):
                        obj.renderer.draw(SELECTED_EDGE_COLOR, 3, pattern=member)
                        pair = (obj.as_pointer(), member.as_pointer())
                        if pair not in drawn_handles:
                            drawn_handles.add(pair)
                            obj.renderer.draw_handles((0, 1, 0, 1), 2, pattern=member)
                    elif isinstance(obj, Vertex2D):
                        points_renderer.add_point(member, obj)
                        if isinstance(parent, Edge2D):
                            pair = (parent.as_pointer(), member.as_pointer())
                            if pair not in drawn_handles:
                                drawn_handles.add(pair)
                                parent.renderer.draw_handles((0, 1, 0, 1), 2, pattern=member)
        if in_edge_mode and qmyi.edit_sub_mode in ("ADD_VERTEX", "ADD_SPLINE_POINT"):
            if project.nearest_point is not None:
                points_renderer.add_point(project.patterns[project.nearest_pattern], project.nearest_point)

        if qmyi.edit_mode == "SEWING":
            sewings = project.sewings
            gpu.state.line_width_set(5.0)
            for s in sewings:
                if self.last_edit_mode != qmyi.edit_mode:
                    s.need_render_update = True
                s.update()
                is_selected = s.side1.is_selected or s.side2.is_selected
                s.renderer.draw(dashed_line=is_selected)
            if qmyi.edit_sub_mode == "ADD_SEWING1":
                # console.info("edge1",project.selected_sewing_edge1)
                if project.selected_sewing_edge1 is not None:
                    # The highlight goes on the member the first click was made
                    # on: the edge is shared by its chain, and the chain's owner
                    # is not necessarily the pattern the pointer was over.
                    project.selected_sewing_edge1.renderer.draw(
                        color=(0.2, 0.8, 0.8, 1), thickness=10.0,
                        pattern=project.selected_sewing_pattern1)
                    self.draw_sewing_direction_preview(context, project)
            # Every sewing tool snaps to the points of a chain - drawing one,
            # moving one, or joining two edges - so they are shown for the whole
            # mode rather than for one of its sub-modes.
            self.draw_sewing_points(shader, project)
        points_renderer.draw(SELECTED_VERTEX_COLOR, 10)

        if self.tool_polyline and len(self.tool_polyline) > 1:
            # One polyline, one batch: an outline has a sample per few
            # millimetres and drawing it a segment at a time is what made the
            # preview slow.
            polyline_batch = batch_for_shader(
                shader, 'LINE_STRIP', {"pos": self.tool_polyline})
            shader.bind()
            shader.uniform_float("color", TOOL_LINE_COLOR)
            gpu.state.line_width_set(2.5)
            polyline_batch.draw(shader)

        if self.tool_lines:
            # The tool's own preview: the radius it is measuring, the arc it
            # would add. Drawn in its own colour so it is not mistaken for the
            # selection or for a pattern edge.
            coords = []
            for line in self.tool_lines:  # loop: one previewed segment per entry
                coords.append(line.p1)
                coords.append(line.p2)
            tool_batch = batch_for_shader(shader, 'LINES', {"pos": coords})
            shader.bind()
            shader.uniform_float("color", TOOL_LINE_COLOR)
            gpu.state.line_width_set(2.5)
            tool_batch.draw(shader)

        if self.tool_points:
            # What the active tool would act on: drawn over the pattern so the
            # point a click lands on is visible before the click happens.
            for kind, color, size in (("hover", TOOL_POINT_COLOR, 12.0),
                                      ("pivot", TOOL_PIVOT_COLOR, 16.0),
                                      ("target", TOOL_TARGET_COLOR, 16.0)):
                # loop: one kind of tool point per pass
                chosen = [(uuid_value, point) for uuid_value, point, point_kind
                          in self.tool_points if point_kind == kind]
                if not chosen:
                    continue
                tool_renderer = PointsRenderer()
                for uuid_value, point in chosen:  # loop: one tool point
                    pattern = global_data.get_obj_by_uuid(uuid_value, check_uuid=False)
                    if pattern is not None:
                        tool_renderer.add_point(pattern, point)
                tool_renderer.draw(color, size)

        if self.moving_curves:
            for mc in self.moving_curves:
                # The handles come with the members: a drag that moves a handle
                # has to show it where each member is drawn, not only on the one
                # that owns the Sketch.
                mc.renderer.draw_instances((1, 1, 0, 1), 7, handles=True,
                                           handle_color=(0, 1, 0, 1))

        if self.symmetry_axis is not None or self.symmetry_preview:
            shader.bind()
            gpu.state.line_width_set(2.0)
            if self.symmetry_axis is not None:
                shader.uniform_float("color", (0.12, 0.85, 0.95, 1.0))
                batch_for_shader(shader, 'LINES', {"pos": self.symmetry_axis}).draw(shader)
            shader.uniform_float("color", TOOL_LINE_COLOR)
            for path in self.symmetry_preview:  # One strip per connected preview.
                batch_for_shader(shader, 'LINE_STRIP', {"pos": path}).draw(shader)
            if self.symmetry_source:
                shader.uniform_float("color", (0.12, 1.0, 0.38, 1.0))
                for path in self.symmetry_source:
                    batch_for_shader(shader, 'LINE_STRIP', {"pos": path}).draw(shader)
            gpu.state.line_width_set(1.0)
        self.last_edit_mode = qmyi.edit_mode

        # console.info(f"mode: {(time.time() - start_time) * 1000}")
        # start_time = time.time()

        self.draw_hover(qmyi)
        # console.info(f"hover: {(time.time() - start_time) * 1000}")
        # start_time = time.time()

        self.draw_id(context)
        # console.info(f"id: {(time.time() - start_time) * 1000}")
        # start_time = time.time()
        region = context.region

        # self.draw_offscreen_thumbnail(self.id_texture, region)
        # console.info(f"thumbnail: {(time.time() - start_time) * 1000}")
        _publish_frame_time(time.time() - draw_start_time)

    def __del__(self):
        # Only the reference goes: the offscreen belongs to the session (see
        # ``_SESSION_OFFSCREENS``), because releasing a GPU resource from a
        # finalizer means releasing it without a draw context.
        self.id_texture = None
