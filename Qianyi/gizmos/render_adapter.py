"""Blender GPU adapter for the neutral pattern-editor render plan.

The pick pass always uses flat, unfiltered IDs. Visible strokes reuse the
same vertex formats with optional coverage smoothing. A layer is one
batch, and a batch is kept for as long as the layer object it was built from is
the one being drawn - which is what lets a click reuse everything the
selection did not touch.
"""

from __future__ import annotations

from collections import OrderedDict

import gpu
import numpy as np
from gpu.types import GPUShaderCreateInfo
from gpu_extras.batch import batch_for_shader
from . import strokes

from ..render_core import (BlendMode, Primitive, RenderLayer, RenderPlan,
                           encode_pick_ids)


_VERTEX_SOURCE = """
void main()
{
    gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
    gl_PointSize = pointDiameter;
    vColor = color;
}
"""

_FRAGMENT_SOURCE = """
void main()
{
    fragColor = vColor;
}
"""

_BATCH_CACHE_SIZE = 96


class BlenderPlanAdapter:
    """Turn immutable plans into cached Blender GPU batches."""

    def __init__(self):
        self.shader = None
        self._batches: OrderedDict = OrderedDict()
        self._context_key = None

    def clear(self):
        """Drop Python references to context-bound GPU batches."""
        self._batches.clear()
        self.shader = None
        self._context_key = None

    def _ensure_shader(self):
        if self.shader is not None:
            return self.shader
        shader_info = GPUShaderCreateInfo()
        shader_info.vertex_in(0, "VEC2", "pos")
        shader_info.vertex_in(1, "VEC4", "color")
        interface = gpu.types.GPUStageInterfaceInfo("QianyiRenderInterface")
        interface.flat("VEC4", "vColor")
        shader_info.vertex_out(interface)
        shader_info.fragment_out(0, "VEC4", "fragColor")
        shader_info.push_constant("MAT4", "ModelViewProjectionMatrix")
        shader_info.push_constant("FLOAT", "pointDiameter")
        shader_info.vertex_source(_VERTEX_SOURCE)
        shader_info.fragment_source(_FRAGMENT_SOURCE)
        self.shader = gpu.shader.create_from_info(shader_info)
        return self.shader

    @staticmethod
    def _context_token(context):
        return tuple(getattr(item, "as_pointer", lambda: id(item))()
                     for item in (getattr(context, "window", None),
                                  getattr(context, "area", None),
                                  getattr(context, "region", None)))

    def _batch_for(self, layer: RenderLayer, id_pass: bool):
        key = (id(layer), bool(id_pass))
        cached = self._batches.get(key)
        if cached is not None and cached[0] is layer:
            self._batches.move_to_end(key)
            return cached[1]
        shader = self._ensure_shader()
        colors = encode_pick_ids(layer.pick_ids) if id_pass else layer.colors
        if colors is None:
            colors = np.ones((layer.positions.shape[0], 4), dtype=np.float32)
        kwargs = {"pos": layer.positions, "color": colors}
        if layer.indices is None:
            batch = batch_for_shader(shader, layer.primitive.value, kwargs)
        else:
            batch = batch_for_shader(shader, layer.primitive.value, kwargs,
                                     indices=layer.indices)
        # The layer is kept with its batch: the key is its identity, and an
        # object that is released would hand its address to the next one.
        self._batches[key] = (layer, batch)
        self._batches.move_to_end(key)
        while len(self._batches) > _BATCH_CACHE_SIZE:
            self._batches.popitem(last=False)
        return batch

    def _draw(self, layers, id_pass: bool):
        shader = self._ensure_shader()
        shader.bind()
        smooth = not id_pass and strokes.enabled()
        viewport = gpu.state.viewport_get()[2:] if smooth else None
        try:
            for layer in layers:
                gpu.state.blend_set("NONE" if id_pass else layer.blend.value)
                if smooth and layer.primitive != Primitive.TRIS:
                    stroke = (strokes.bind_lines(layer.line_width, viewport=viewport)
                              if layer.primitive == Primitive.LINES else strokes.bind_points(layer.point_size))
                    self._batch_for(layer, False).draw(stroke)
                    continue
                if smooth:
                    shader.bind()
                if layer.primitive == Primitive.LINES:
                    gpu.state.line_width_set(float(layer.line_width))
                elif layer.primitive == Primitive.POINTS:
                    # Vulkan ignores the fixed-function size for custom point shaders.
                    shader.uniform_float("pointDiameter", float(layer.point_size))
                    gpu.state.point_size_set(float(layer.point_size))
                self._batch_for(layer, id_pass).draw(shader)
        finally:
            gpu.state.blend_set(BlendMode.ALPHA.value)
            gpu.state.line_width_set(1.0)
            gpu.state.point_size_set(1.0)

    def draw(self, context, plan: RenderPlan, id_pass: bool = False):
        """Draw all plan layers in their canonical order."""
        self.draw_plans(context, (plan,), id_pass)

    def draw_plans(self, context, plans, id_pass: bool = False):
        """Draw split plans while preserving their shared layer priority."""
        token = self._context_token(context)
        if token != self._context_key:
            # A GPU resource belongs to the context it was made in.
            self._batches.clear()
            self._context_key = token
        layers = [layer for plan in plans if plan is not None
                  for layer in (plan.pick.layers if id_pass else plan.layers)]
        layers.sort(key=lambda layer: layer.order)
        self._draw(layers, id_pass)
