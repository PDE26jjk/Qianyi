"""Coverage smoothing for visible 2D strokes, independent of the ID framebuffer."""

from functools import lru_cache

import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from ..preferences import PACKAGE_NAME


def enabled():
    addon = bpy.context.preferences.addons.get(PACKAGE_NAME)
    return getattr(getattr(addon, "preferences", None), "smooth_strokes", True)


@lru_cache(maxsize=1)
def mesh_shader():
    """One triangle per face instead of two triangles per wire segment."""
    info = gpu.types.GPUShaderCreateInfo()
    info.vertex_in(0, "VEC2", "pos")
    info.push_constant("MAT4", "ModelViewProjectionMatrix")
    info.push_constant("VEC4", "color")
    interface = gpu.types.GPUStageInterfaceInfo("QianyiWire")
    interface.smooth("VEC3", "bary")
    info.vertex_out(interface)
    info.fragment_out(0, "VEC4", "fragColor")
    info.vertex_source("""
        void main() {
            gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
            bary = vec3(0.0);
            bary[gl_VertexID % 3] = 1.0;
        }
    """)
    info.fragment_source("""
        void main() {
            vec3 dx = dFdx(bary), dy = dFdy(bary);
            vec3 dist = bary * inversesqrt(max(dx * dx + dy * dy, vec3(1e-18)));
            float nearest = min(dist.x, min(dist.y, dist.z));
            fragColor = vec4(color.rgb, color.a * clamp(1.0 - nearest, 0.0, 1.0));
        }
    """)
    return gpu.shader.create_from_info(info)


@lru_cache(maxsize=2)
def _point_shader(uniform):
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant("MAT4", "ModelViewProjectionMatrix")
    info.push_constant("FLOAT", "diameter")
    info.vertex_in(0, "VEC2", "pos")
    if uniform:
        info.push_constant("VEC4", "color")
    else:
        info.vertex_in(1, "VEC4", "color")
    interface = gpu.types.GPUStageInterfaceInfo("QianyiDot")
    interface.flat("VEC4", "tint")
    info.vertex_out(interface)
    info.fragment_out(0, "VEC4", "fragColor")
    info.vertex_source("""
        void main() {
            gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
            gl_PointSize = diameter + 1.0;
            tint = color;
        }
    """)
    info.fragment_source("""
        void main() {
            float distancePx = length(gl_PointCoord - vec2(0.5)) * (diameter + 1.0);
            float coverage = clamp(0.5 * (diameter + 1.0) - distancePx, 0.0, 1.0);
            fragColor = vec4(tint.rgb, tint.a * coverage);
        }
    """)
    return gpu.shader.create_from_info(info)


@lru_cache(maxsize=2)
def _line_shader(uniform):
    return gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR' if uniform else 'POLYLINE_FLAT_COLOR')


def bind_lines(width, color=None, viewport=None):
    shader = _line_shader(color is not None)
    shader.bind()
    shader.uniform_float("viewportSize", viewport or gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", float(width))
    shader.uniform_bool("lineSmooth", (True,))
    if color is not None:
        shader.uniform_float("color", color)
    return shader


def bind_points(size, color=None):
    shader = _point_shader(color is not None)
    shader.bind()
    shader.uniform_float("diameter", float(size))
    if color is not None:
        shader.uniform_float("color", color)
    gpu.state.point_size_set(size + 1.0)
    return shader


def draw_batch(batch, matrix, color, width, *, points=False):
    """Draw cached local-space geometry in the current 2D editor view."""
    gpu.state.blend_set('ALPHA')
    with gpu.matrix.push_pop():
        gpu.matrix.multiply_matrix(matrix)
        shader = bind_points(width, color) if points else bind_lines(width, color)
        batch.draw(shader)


def draw(primitive, positions, color, width):
    """Immediate view-space geometry, including temporary tool lines."""
    if not len(positions):
        return
    gpu.state.blend_set('ALPHA')
    if primitive == 'POINTS':
        if enabled():
            shader = bind_points(width, color)
            batch_for_shader(shader, primitive, {"pos": positions}).draw(shader)
            return
        gpu.state.point_size_set(width)
        shader = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
        shader.bind()
        shader.uniform_float("size", float(width))
        shader.uniform_float("color", color)
        batch_for_shader(shader, primitive, {"pos": positions}).draw(shader)
        return
    elif enabled():
        shader = bind_lines(width, color)
        batch_for_shader(shader, primitive, {"pos": positions}).draw(shader)
        return
    else:
        gpu.state.line_width_set(width)
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("color", color)
    batch_for_shader(shader, primitive, {"pos": positions}).draw(shader)
