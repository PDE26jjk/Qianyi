"""Shared stroke for transient 2D operations. Never used by the pick pass."""

from contextlib import contextmanager

import gpu
from gpu_extras.batch import batch_for_shader

from ..preferences import preview_line_style


@contextmanager
def preview_stroke(context):
    color, width = preview_line_style(context)
    previous_width = gpu.state.line_width_get()
    previous_blend = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.line_width_set(width)
        yield color, width
    finally:
        gpu.state.line_width_set(previous_width)
        gpu.state.blend_set(previous_blend)


def draw_segments(context, positions):
    with preview_stroke(context) as (color, _):
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        shader.bind()
        shader.uniform_float("color", color)
        batch_for_shader(shader, 'LINES', {"pos": positions}).draw(shader)


def draw_pen_preview(context, state):
    if state.moving_curves:
        with preview_stroke(context) as (color, width):
            for curve in state.moving_curves:
                curve.renderer.draw_preview(color, width)
