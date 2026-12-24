import math

import bpy
import gpu
import mathutils
import numpy as np
from gpu.types import GPUShader
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix

from .base_renderer import BaseRenderer
from .. import global_data

from ..utilities.coords_transform import create_2d_matrix, create_2d_matrix_invert


# The grain line is drawn rotated a quarter turn: every other garment tool
# draws the default warp direction vertically on the pattern, while this
# add-on's stored grain direction of 0 is the +X axis. Only the drawing is
# rotated - the value handed to the engine is the pattern's own `grain_dir`.
GRAIN_DISPLAY_ROTATION = math.pi / 2


class PatternRenderer(BaseRenderer):
    identity_attribute = "pattern_uuid"

    def __init__(self, pattern):
        super().__init__()
        self.batch_edge = None
        self.batch_vertex = None
        self.batch_spline_point = None
        self.batch_grain_dir = None
        self.batch_invalid = None
        self.invalid_marker = None
        self.pattern_uuid = pattern.global_uuid

    @property
    def pattern(self):
        return global_data.get_obj_by_uuid(self.pattern_uuid, False)

    def update_batch_edge(self, render_points):
        # 创建批次
        self.batch_edge = batch_for_shader(
            self.shader, 'LINE_LOOP',
            {"pos": render_points},
        )

    def update_batch_vertex(self, vertex_points):
        # 创建批次
        self.batch_vertex = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": vertex_points},
        )

    def update_batch_spline_point(self, spline_points):
        self.batch_spline_point = batch_for_shader(
            self.shader, 'POINTS',
            {"pos": spline_points},
        )

    def update_batch_grain_dir(self):
        pattern = self.pattern
        if not pattern:
            return

        center = pattern.center
        bbox = pattern.get_bbox()
        size = min(bbox[1] - bbox[0])
        length = max(float(size) * 0.25, 1.0)
        angle = pattern.grain_dir + GRAIN_DISPLAY_ROTATION
        direction = np.array((math.cos(angle), math.sin(angle)), dtype=np.float32)
        normal = np.array((-direction[1], direction[0]), dtype=np.float32)
        tip = center + direction * length
        head_length = length * 0.25
        head_width = length * 0.12
        arrow_points = np.array((
            center,
            tip,
            tip - direction * head_length + normal * head_width,
            tip,
            tip - direction * head_length - normal * head_width,
        ), dtype=np.float32)
        self.batch_grain_dir = batch_for_shader(
            self.shader, 'LINES', {"pos": arrow_points},
        )

    def draw_grain_dir(self, color=(0.5, 0.5, 0.5, 1.0), thickness=2.0):
        if not self.pattern:
            return
        self.update_batch_grain_dir()
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(thickness)
        self.shader.bind()
        self.update_model_matrix(self.pattern.calc_matrix())
        self.shader.uniform_float("color", color)
        self.batch_grain_dir.draw(self.shader)

    def draw_edges(self, color=(1.0, 1.0, 1.0, 0.5), thickness=1.0):
        if not self.batch_edge:
            self.update_batch_edge(self.pattern.render_points)
        if not self.pattern:
            return
        # self.pattern.update_render_points()
        # 设置GPU状态
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(thickness)
        # gpu.state.depth_test_set('NONE')

        self.shader.bind()
        transform_matrix = self.pattern.calc_matrix()

        # self.shader.uniform_float("ModelMatrix", transform_matrix)
        self.update_model_matrix(transform_matrix)
        self.shader.uniform_float("color", color)
        self.batch_edge.draw(self.shader)

    def update_batch_invalid(self, point, size):
        x, y = float(point[0]), float(point[1])
        self.batch_invalid = batch_for_shader(
            self.shader, 'LINES',
            {"pos": ((x - size, y), (x + size, y), (x, y - size), (x, y + size))},
        )
        self.invalid_marker = (x, y, size)

    def draw_invalid_marker(self, point, color=(1.0, 0.25, 0.2, 1.0), size=5.0):
        """A cross where the outline crosses itself.

        `size` is in pattern space, so the marker keeps its size relative to
        the pattern whatever transform that pattern is drawn with.
        """
        if not self.pattern:
            return
        target = (float(point[0]), float(point[1]), size)
        if self.batch_invalid is None or self.invalid_marker != target:
            self.update_batch_invalid(point, size)
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(3.0)
        self.shader.bind()
        self.update_model_matrix(self.pattern.calc_matrix())
        self.shader.uniform_float("color", color)
        self.batch_invalid.draw(self.shader)

    def draw_instance_edges(self, anchor, rotation, mirror=False, scale=(1, 1),
                            *, color, thickness):

        if not self.batch_edge:
            self.update_batch_edge(self.pattern.render_points)

        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(thickness)
        self.shader.bind()

        final_scale_x = scale[0] * (-1 if mirror else 1)
        final_scale_y = scale[1]
        model_mat = create_2d_matrix(scale=(final_scale_x, final_scale_y), rotation=rotation, offset=anchor)
        from . import strokes
        if strokes.enabled():
            strokes.draw_batch(self.batch_edge, model_mat, color, thickness)
            return
        self.update_model_matrix(model_mat)
        self.shader.uniform_float("color", color)
        self.batch_edge.draw(self.shader)

    def draw_vertices(self, color=(1.0, 1.0, 1.0, 0.5)):
        if not self.shader:
            return
        if not self.batch_vertex:
            self.pattern.update_render_vertex()
        if not self.batch_spline_point:
            self.pattern.update_render_spline_point()

        gpu.state.blend_set('ALPHA')

        self.shader.bind()
        transform_matrix = self.pattern.calc_matrix()
        self.update_model_matrix(transform_matrix)
        self.shader.uniform_float("color", color)
        gpu.state.point_size_set(8)
        self.batch_vertex.draw(self.shader)

        self.shader.uniform_float("color", (1, 0.2, 0., 0.8))
        gpu.state.point_size_set(5)
        self.batch_spline_point.draw(self.shader)
