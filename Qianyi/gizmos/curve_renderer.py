import math
import bpy
import gpu
import numpy as np
from gpu.types import GPUShader
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix

from ..utilities.console import console
from ..model.model_data import owner_pattern
from .base_renderer import BaseRenderer
from . import strokes
from .moving_curve import MovingCurve
from .. import global_data
from ..utilities.coords_transform import create_2d_matrix


class CurveRenderer(BaseRenderer):
    identity_attribute = "edge_uuid"

    def __init__(self, edge):
        super().__init__()
        self.batch = None
        self.handles_line_batch = None
        self.handle1_point_batch = None
        self.handle2_point_batch = None
        self.edge_uuid = edge.global_uuid
        if self.edge_uuid == -1:
            raise Exception(f"edge {edge} is invalid!")
        self.update_batch()

    @property
    def edge(self):
        # Tolerant lookup: drawing must never be what fails when an edge the
        # renderer was made for is gone, it must simply draw nothing.
        e = global_data.get_obj_by_uuid(self.edge_uuid, False)
        if e is None:
            console.warning(f"edge {self.edge_uuid} not found")
        return e

    def update_batch(self):
        if not self.edge or not hasattr(self.edge, 'render_points'):
            console.debug(f"edge {self.edge_uuid} has no render points")
            return
        edge = self.edge
        render_points = edge.render_points
        self.batch = batch_for_shader(
            self.shader, 'LINE_STRIP',
            {"pos": render_points.astype(dtype=np.float32)},
        )
        self.handle1_point_batch = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": [edge.handle1.co]},
        )
        self.handle2_point_batch = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": [edge.handle2.co]},
        )
        lines = []
        if edge.handle1_type != "VECTOR":
            lines.extend((edge.vertex0.co, edge.handle1.co))
        if edge.handle2_type != "VECTOR":
            lines.extend((edge.vertex1.co, edge.handle2.co))

        self.handles_line_batch = batch_for_shader(
            self.shader, 'LINES',
            {"pos": lines},
        )

    def draw(self, color=(1.0, 1.0, 1.0, 0.5), thickness=1.0, draw_id=False, pattern=None):
        """
        Args:
            color: 颜色 (R, G, B, A)
            thickness: 线宽
            draw_id: draw_id
            pattern: the pattern to draw this edge for. An edge serves the whole
                instance chain, so it is drawn once per member, and each draw
                needs that member's transform; left out, the pattern that owns the
                edge's Sketch (the chain's first member) is used.
        """
        if not self.edge:
            return
        if not self.batch:
            self.update_batch()

        if draw_id:
            gpu.state.blend_set('NONE')
        else:
            gpu.state.blend_set('ALPHA')

        if pattern is None:
            pattern = owner_pattern(self.edge)
        if pattern is None:
            return

        # gpu.state.depth_test_set('NONE')
        gpu.state.line_width_set(thickness)
        self.shader.bind()

        transform_matrix = pattern.calc_matrix()

        if not draw_id and strokes.enabled():
            strokes.draw_batch(self.batch, transform_matrix, color, thickness)
            return
        self.update_model_matrix(transform_matrix)
        self.shader.uniform_float("color", color)
        self.batch.draw(self.shader)

    def draw_instances(self, color=(1.0, 1.0, 1.0, 0.5), thickness=1.0,
                       handles=False, handle_color=(0.0, 1.0, 0.0, 1.0)):
        """Draw this edge once for every member of its instance chain.

        `handles` also draws the handles of each member, where that member is:
        a preview that moves a handle has to show it on every pattern the edge is
        drawn on, and drawing them once would put them on the member that owns
        the Sketch and nowhere else.
        """
        if not self.edge:
            return
        if not self.batch:
            self.update_batch()
        owner = owner_pattern(self.edge)
        if owner is None:
            return
        patterns = owner.sketch_members()
        if not patterns:
            return

        if strokes.enabled():
            for pattern in patterns:
                matrix = pattern.calc_matrix()
                strokes.draw_batch(self.batch, matrix, color, thickness)
                if handles:
                    self._smooth_handles(matrix, handle_color, thickness)
            return
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(thickness)
        self.shader.bind()
        for pattern in patterns:
            # Drawing handles changes the uniform before the next instance.
            self.shader.uniform_float("color", color)
            transform_matrix = pattern.calc_matrix()
            self.update_model_matrix(transform_matrix)
            self.batch.draw(self.shader)
            if handles:
                self.draw_handles(handle_color, thickness, pattern=pattern)

    def _smooth_handles(self, matrix, color, thickness):
        edge = getattr(self, "moving_edge", None) or self.edge
        if edge.handle1_type == edge.handle2_type == "VECTOR":
            return
        strokes.draw_batch(self.handles_line_batch, matrix, color, thickness)
        for kind, batch in ((edge.handle1_type, self.handle1_point_batch),
                            (edge.handle2_type, self.handle2_point_batch)):
            if kind != "VECTOR":
                strokes.draw_batch(batch, matrix, (1, 1, 1, 1), thickness * 2, points=True)

    def draw_handles(self, color=(1.0, 1.0, 1.0, 0.5), thickness=1.0, draw_id=False,
                     pattern=None, handle_ids=None):
        """Draw an edge's handles, for `pattern` when one is given.

        `handle_ids` are the ids to draw the two handle points with in the pick
        pass; they come from the pattern, because each member draws its own pair.
        """
        if not self.edge:
            return
        if not self.batch:
            self.update_batch()

        if draw_id:
            gpu.state.blend_set('NONE')
        else:
            gpu.state.blend_set('ALPHA')

        edge = self.edge
        if pattern is None:
            pattern = owner_pattern(edge)
        if pattern is None:
            return

        # gpu.state.depth_test_set('NONE')
        gpu.state.line_width_set(thickness)
        gpu.state.point_size_set(thickness * 2)
        self.shader.bind()

        transform_matrix = pattern.calc_matrix()
        if not draw_id and strokes.enabled():
            self._smooth_handles(transform_matrix, color, thickness)
            return

        self.update_model_matrix(transform_matrix)
        self.shader.uniform_float("color", color)
        if not draw_id:
            self.handles_line_batch.draw(self.shader)
        self.shader.uniform_float("color", (1, 1, 1, 1))
        if edge.handle1_type != "VECTOR":
            if draw_id:
                identifier = (handle_ids[0] if handle_ids is not None
                              and handle_ids[0] is not None else edge.handle1.global_uuid)
                self.shader.uniform_float("color",
                                          global_data.temp_draw_manager.index_to_rgb(identifier))
            self.handle1_point_batch.draw(self.shader)
        if edge.handle2_type != "VECTOR":
            if draw_id:
                identifier = (handle_ids[1] if handle_ids is not None
                              and handle_ids[1] is not None else edge.handle2.global_uuid)
                self.shader.uniform_float("color",
                                          global_data.temp_draw_manager.index_to_rgb(identifier))
            self.handle2_point_batch.draw(self.shader)


class MovingCurveRenderer(CurveRenderer):
    def __init__(self, moving_edge: MovingCurve):
        self.moving_edge = moving_edge
        if moving_edge.edge_uuid != -1:
            super().__init__(moving_edge.edge)
        else:
            BaseRenderer.__init__(self)

    def update_batch(self):
        edge = self.moving_edge
        render_points = edge.render_points
        # console.warning("update_batch mc", render_points.dtype, render_points)

        self.batch = batch_for_shader(
            self.shader, 'LINE_STRIP',
            {"pos": np.ascontiguousarray(render_points.astype(dtype=np.float32))},
        )
        self.handle1_point_batch = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": [edge.handle1.co]},
        )
        self.handle2_point_batch = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": [edge.handle2.co]},
        )
        lines = []
        if edge.handle1_type != "VECTOR":
            lines.extend((edge.vertex0.co, edge.handle1.co))
        if edge.handle2_type != "VECTOR":
            lines.extend((edge.vertex1.co, edge.handle2.co))

        self.handles_line_batch = batch_for_shader(
            self.shader, 'LINES',
            {"pos": lines},
        )

    def draw_preview(self, color, thickness, offset=(0, 0)):
        if not self.batch:
            self.update_batch()

        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(thickness)
        self.shader.bind()
        self.shader.uniform_float("color", color)

        transform_matrix = create_2d_matrix(offset=offset)
        if strokes.enabled():
            strokes.draw_batch(self.batch, transform_matrix, color, thickness)
            self._smooth_handles(transform_matrix, color, thickness)
            return
        self.update_model_matrix(transform_matrix)
        self.batch.draw(self.shader)
        gpu.state.point_size_set(thickness * 2)
        self.handles_line_batch.draw(self.shader)
        self.shader.uniform_float("color", (1, 1, 1, 1))
        if self.moving_edge.handle1_type != "VECTOR":
            self.handle1_point_batch.draw(self.shader)
        if self.moving_edge.handle2_type != "VECTOR":
            self.handle2_point_batch.draw(self.shader)
