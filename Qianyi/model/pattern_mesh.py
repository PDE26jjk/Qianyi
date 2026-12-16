import ctypes
import hashlib
import time

import numpy as np
import bpy

from ..utilities.console import console_print, console
from math import radians

# from mathutils.geometry import delaunay_2d_cdt

def profiling() -> bool:
    """Whether a mesh build prints what each of its phases cost.

    The Debug panel's switch, off by default: it is a diagnostic, not something
    a session pays for.
    """
    try:
        return bool(bpy.context.scene.qmyi.mesh_profile)
    except Exception:
        return False


def _mark(name, started) -> float:
    """Print one phase's cost and return the time the next phase starts at."""
    now = time.time()
    if profiling():
        console_print(f"  [mesh] {name}: {now - started:.4f}")
    return now


def triangulator_choice() -> int:
    """Which triangulator the sampler runs: the solver debug panel's setting.

    gDel2D is the mature one; gCDT is newer and faster but still unstable on
    some inputs, so anything that cannot read the setting falls back to gDel2D.
    """
    try:
        return int(bpy.context.scene.qmyi.triangulator)
    except Exception:
        return 0


def memmove(target_pointer, array) -> None:
    """Copy a numpy array over data Blender owns, without going through RNA."""
    ctypes.memmove(target_pointer, array.ctypes.data_as(ctypes.c_char_p), array.nbytes)


# The UV layer every pattern mesh carries. The name is Blender's own default, so
# a material or an exporter reads it without being told which layer to use.
UV_LAYER_NAME = "UVMap"


def uv_scale_value() -> float:
    """The scene's UV scale, or 1.0 when it cannot be read.

    Pattern space is metres and the seed is the pattern-space position times
    this number, so the default makes one metre of pattern one unit of UV. It is
    read when a UV is seeded - the first mesh build and every reset - and never
    applied to a UV that already exists.
    """
    try:
        return float(bpy.context.scene.qmyi.uv_scale)
    except Exception:
        return 1.0


def read_vertex_uv(mesh, loop_vertex=None):
    """The mesh's ``UVMap`` layer as an (N, 2) float32 array, or None.

    One value per vertex: this add-on writes every loop of a vertex the same, so
    a loop's value is the vertex's value, and a layer a user changed in the UV
    editor is read back the way the user left it. None when the mesh carries no
    layer to read.

    ``loop_vertex`` may be the loop vertex indices the caller already holds -
    the triangles the mesh was built from, in loop order - so the read does not
    have to pull them back out of Blender, which costs more than the UVs do.
    """
    layer = mesh.uv_layers.get(UV_LAYER_NAME)
    if layer is None:
        return None
    num_vertices = len(mesh.vertices)
    num_loops = len(mesh.loops)
    if num_vertices == 0 or num_loops == 0 or len(layer.data) != num_loops:
        return None
    if loop_vertex is None:
        loop_vertex = np.empty(num_loops, dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", loop_vertex)
    else:
        loop_vertex = np.ascontiguousarray(loop_vertex, dtype=np.int32).reshape(-1)
        if loop_vertex.size != num_loops:
            return None
    loop_uv = np.empty(num_loops * 2, dtype=np.float32)
    layer.data.foreach_get("uv", loop_uv)
    # numpy: a scatter, not a sort - every loop of a vertex carries that
    # vertex's UV, so the last one written wins and no unique pass is needed.
    uv = np.zeros((num_vertices, 2), dtype=np.float32)
    uv[loop_vertex] = loop_uv.reshape(-1, 2)
    return uv


def write_vertex_uv(mesh, uv, loop_vertex=None) -> None:
    """Write one UV per vertex into the mesh's ``UVMap`` layer.

    Every loop takes the UV of the vertex it references, which is the shape this
    add-on writes and reads. ``loop_vertex`` may be the loop vertex indices the
    caller already holds (the triangles it just wrote), so a rebuild does not
    have to read them back.
    """
    num_loops = len(mesh.loops)
    if num_loops == 0:
        return
    layer = mesh.uv_layers.get(UV_LAYER_NAME)
    if layer is None:
        layer = mesh.uv_layers.new(name=UV_LAYER_NAME)
    if loop_vertex is None:
        loop_vertex = np.empty(num_loops, dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", loop_vertex)
    loop_uv = np.ascontiguousarray(np.asarray(uv, dtype=np.float32)[loop_vertex])
    layer.data.foreach_set("uv", loop_uv.ravel())


def seed_pattern_uv(pattern, positions, scale=1.0):
    """The UV a pattern starts from: its pattern-space position times ``scale``.

    The mesh is written in unmirrored pattern space and mirrored by the object's
    own scale, so a mirrored pattern's ``u`` is negated here; without that the
    object's scale would read the texture flipped.
    """
    uv = np.array(np.asarray(positions, dtype=np.float32)[:, :2], dtype=np.float32)
    uv *= float(scale)
    if pattern.is_mirror:
        uv[:, 0] = -uv[:, 0]
    return uv


def mirror_pattern_uv(mesh) -> bool:
    """Mirror a mesh's ``UVMap`` in place; True when there was one to mirror.

    A pattern's mirror flag changes the object's scale, not the geometry, so
    nothing rebuilds the mesh when it is toggled. The UV has to be mirrored here
    instead, or the texture reads flipped after the toggle.
    """
    layer = mesh.uv_layers.get(UV_LAYER_NAME)
    if layer is None or len(layer.data) == 0:
        return False
    uv = np.empty(len(layer.data) * 2, dtype=np.float32)
    layer.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    uv[:, 0] = -uv[:, 0]
    layer.data.foreach_set("uv", uv.ravel())
    return True


def _map_pin_weights(weights, old_xy, triangles, query, faces, source):
    """Carry painted regions and isolated point constraints through one remesh."""
    mapped = weights[source]
    # A connected group covers material. A single marked vertex instead
    # represents one attachment, even when the new grid is much finer.
    active = weights > 0
    isolated = active.copy()
    isolated[triangles[np.count_nonzero(active[triangles], axis=1) >= 2]] = False
    if not np.any(isolated):
        return mapped

    mapped[isolated[source]] = 0
    # Reuse the inverse map: only samples in an incident old triangle can
    # inherit its isolated pin. Pick one by distance in material space, not
    # by vertex order. A deleted region may have no remaining candidate.
    targets, corners = np.nonzero(isolated[faces])
    if targets.size:
        parents = faces[targets, corners]
        delta = old_xy[parents] - query[targets]
        distance_sq = np.einsum("ij,ij->i", delta, delta)
        order = np.lexsort((distance_sq, parents))
        chosen = order[np.r_[True, np.diff(parents[order]) != 0]]
        np.maximum.at(mapped, targets[chosen], weights[parents[chosen]])
    return mapped


def _curve_layout(pattern):
    sizes = np.array([pattern.mesh_edge_point_outer_size,
                      *[pattern.line_sizes[i] for i in range(len(pattern.internal_lines))]],
                     dtype=np.int32)
    holes = np.array([0, *[line.is_hole for line in pattern.internal_lines]], dtype=np.int32)
    return sizes, holes


def _mesh_signature(pattern, basis, triangles):
    """Identify the sampler inputs and the *ordered* material mesh they produced."""
    import Qianyi_DP

    digest = hashlib.blake2b(digest_size=20, person=b"QY-mesh-v1")
    options = (getattr(Qianyi_DP, "__version__", ""), triangulator_choice(),
               float(pattern.granularity), bool(pattern.is_mirror))
    digest.update(repr(options).encode())
    # The simulated shape, UVs and pin weights belong to the user. None
    # affects the tessellation, and none should be reprojected on a cache hit.
    for array in (pattern.mesh_edge_points, pattern.mesh_edge_point_indices,
                  *_curve_layout(pattern), np.asarray(basis, dtype=np.float32),
                  np.asarray(triangles, dtype=np.int32).reshape(-1, 3)):
        array = np.ascontiguousarray(array)
        digest.update(repr((array.shape, array.dtype.str)).encode())
        digest.update(array)
    return digest.hexdigest()


def restore_saved_mesh(pattern):
    """Restore a cold session's triangle cache only for a verified mesh."""
    obj = pattern.mesh_object
    if not pattern.mesh_signature or obj is None or obj.type != 'MESH':
        return False
    props = obj.qmyi_simulation_props
    mesh = obj.data
    if (props.pattern_uuid != pattern.global_uuid or mesh.shape_keys is None
            or props.simulation_key_name not in mesh.shape_keys.key_blocks
            or not mesh.polygons or len(mesh.loops) != 3 * len(mesh.polygons)):
        return False
    basis = props.get_pattern_vertices()
    if basis is None:
        return False
    triangles = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", triangles)
    if _mesh_signature(pattern, basis, triangles) != pattern.mesh_signature:
        return False
    pattern.mesh_triangles = triangles.reshape(-1, 3)
    return True


def generate_pattern_mesh(pattern, granularity, mesh_obj, scale_data=None):
    points = pattern.mesh_edge_points
    if len(points) < 3:
        return mesh_obj
    start_time = time.time()
    edge_points = np.array(points, dtype=np.float32)
    edge_points /= 1000
    # edges = [(i, (i + 1) % len(edge_points)) for i in range(len(edge_points))]
    # boundary = [np.min(edge_points, axis=0) - 0.5, np.max(edge_points, axis=0) + 0.5]
    # boundary = ((boundary[0] + boundary[1]) / 2, boundary[1] - boundary[0] + 2)
    # BoundaryTree = QuadTree.BoundaryTree
    # quadtree = BoundaryTree(boundary[0][0], boundary[0][1], boundary[1][0], boundary[1][1], [edge_points],
    #                         max_depth=16, min_size=0.5)

    # console_print("quadtree: ", time.time() - start_time)
    start_time = time.time()
    # point_offset = np.array((quadtree.root.xmin, quadtree.root.ymin))

    # def checker(point):
    #     return quadtree.check_inside(point + point_offset) < 0

    # sampling_points = poisson_disk_sampling(*boundary[1], granularity, (edge_points - point_offset).tolist(), checker,
    #                                         9) + point_offset
    #
    # points = np.vstack((edge_points, sampling_points[len(edge_points):]))
    # next_point = np.array([((i + 1) % len(edge_points)) for i in range(len(edge_points))], dtype=np.int32)
    # sampling_points = taichi_mgr.execute(sample_points,edge_points, next_point, granularity).result()
    import Qianyi_DP as qydp
    geometry = qydp.geometry
    curve_sizes, is_holes = _curve_layout(pattern)
    all_points, triangles = geometry.sample_points(edge_points, pattern.mesh_edge_point_indices,
                                                   curve_sizes, is_holes, float(granularity),
                                                   triangulator=triangulator_choice())
    console_print("sample_points: ", time.time() - start_time)
    start_time = time.time()
    # all_points = np.vstack((edge_points, sampling_points))
    # constraint = np.column_stack([np.arange(next_point.size), next_point]).astype(np.int32)
    # triangles = geometry.delaunay_2d(all_points, constraint)
    # triangles = geometry.sample_points_dbg(edge_points, edge_points).reshape(-1,3)

    # result = delaunay_2d_cdt(
    #     points,  # 位置参数1: 顶点坐标
    #     edges,  # 位置参数2: 边列表
    #     [],  # 位置参数3: 面列表
    #     2,  # 位置参数4: 输出类型
    #     1e-5,  # 位置参数5: epsilon值
    #     False  # 位置参数6: 是否需要原始ID映射
    # )
    # (out_verts, out_edges, out_faces, orig_verts, orig_edges, orig_faces) = result
    # console_print("delaunay: ", time.time() - start_time)
    # start_time = time.time()
    map_vertices = None
    map_uv = None
    res_index = None
    res_weight = None
    tris = None
    pin_groups = {}
    if mesh_obj is None:
        mesh = bpy.data.meshes.new("DistMesh2D_Mesh")
        mesh_obj = bpy.data.objects.new("DistMesh2D_Object", mesh)
        mesh_obj.rotation_euler.x = radians(90)
    else:
        mesh = mesh_obj.data
        sim_props = mesh_obj.qmyi_simulation_props
        for key in (sim_props.fix_pin_group_name, sim_props.attach_pin_group_name):
            if key in mesh_obj.vertex_groups:
                weights = sim_props.get_vertex_group_weight(key)
                if np.any(weights):
                    pin_groups[key] = weights
        # What this mesh holds right now is the source of everything carried
        # across the rebuild, so all of it is read before the geometry is
        # cleared - the clear takes the UV layer with it. The positions come
        # first, because the UV is only read when there is something to map it
        # from.
        stamp = time.time()
        old_pattern_vertices = sim_props.get_pattern_vertices()
        stamp = _mark("read base shape key", stamp)
        if old_pattern_vertices is None and mesh.uv_layers.get(UV_LAYER_NAME) is not None:
            # A mesh whose pattern has no base shape key - one written before the
            # keys existed, or one whose keys were removed - still carries its
            # sample positions on its own vertices.
            mesh_positions = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", mesh_positions)
            old_pattern_vertices = mesh_positions.reshape(-1, 3)[:, :2]
        old_uv = None
        if old_pattern_vertices is not None:
            # The triangles of the mesh that is about to be replaced: the
            # ones this function wrote last time. Reading them back from
            # Blender re-tessellates the whole old mesh first, so the array
            # that was written is kept on the pattern and used again; the
            # read-back stays as the fallback for a mesh someone else built.
            stored = pattern.mesh_triangles
            if stored is not None and len(stored) == len(mesh.polygons):
                tris = stored
                stamp = _mark("reuse the triangles written last time", stamp)
            else:
                tris = np.zeros(len(mesh.loop_triangles) * 3, dtype=np.int32)
                stamp = _mark("loop_triangles buffer", stamp)
                mesh.loop_triangles.foreach_get("vertices", tris)
                stamp = _mark("loop_triangles read (fallback)", stamp)
                tris = tris.reshape(-1, 3)
            query = all_points
            if pattern.pending_basis_angle:
                # Undo the material basis change only for the old-mesh lookup.
                c, s = np.cos(pattern.pending_basis_angle), np.sin(pattern.pending_basis_angle)
                query = np.ascontiguousarray(all_points @ np.array(((c, -s), (s, c)), dtype=np.float32))
            res_index, res_weight = geometry.find_map_weight(old_pattern_vertices, tris, query,
                                                             map_bounds=scale_data is not None)
            stamp = _mark("find_map_weight (old triangles -> new points)", stamp)
            if pin_groups and not np.array_equal(old_pattern_vertices, query):
                # The sampler can reorder points even when the count stays the
                # same. Use the strongest material corner for painted groups:
                # blending even a small weight can enable a new solver pin.
                faces = tris[res_index]
                source = faces[np.arange(len(query)), np.argmax(res_weight, axis=1)]
                pin_groups = {
                    key: _map_pin_weights(weights, old_pattern_vertices, tris, query, faces, source)
                    for key, weights in pin_groups.items()
                }
            # The layer the mesh holds now is what the carry maps, and the loop
            # order it is folded back from is the same triangles, so neither
            # needs a read of its own.
            old_uv = read_vertex_uv(mesh, tris.ravel())
            stamp = _mark("read the current UVMap", stamp)
        old_sim_vertices = sim_props.get_simulation_vertices() if mesh.shape_keys else None
        stamp = _mark("read simulation shape key", stamp)
        if old_sim_vertices is not None and res_index is not None:
            tri_verts_idx = tris[res_index]
            selected_attrs = old_sim_vertices[tri_verts_idx]

            # 使用 einsum 进行批量乘法求和
            # 'ij,ijk->ik' 含义：
            # i: 查询点数量 M
            # j: 三个顶点 (3)
            # k: 属性维度 K
            # 对 j 维度进行相乘并求和，保留 i 和 k
            map_vertices = np.einsum('ij,ijk->ik', res_weight, selected_attrs, dtype=np.float32)
            stamp = _mark(f"mix attributes ({selected_attrs.shape[1]} values per vertex)",
                          stamp)
            if scale_data is not None:
                scale_factor, offset = scale_data
                map_vertices = map_vertices * scale_factor + np.asarray(offset, dtype=np.float32)
        if old_uv is not None and res_index is not None:
            # The UV is one more per-vertex attribute, carried by the very same
            # weights the simulated vertices are: it follows the fabric wherever
            # they do, and a user's edit of the layer is what gets carried.
            map_uv = np.einsum('ij,ijk->ik', res_weight, old_uv[tris[res_index]],
                               dtype=np.float32)
            stamp = _mark("mix UVs onto the new points", stamp)

        # The mesh is rebuilt in full every time. The point order the sampler
        # returns changes between runs, and the attributes and vertex groups on
        # this mesh are indexed by it, so keeping the old arrays would leave them
        # describing the wrong vertices: the arrays are cleared and the whole
        # mesh is written again, every run.
        mesh.clear_geometry()
    if mesh_obj.name not in bpy.context.collection.objects:
        bpy.context.collection.objects.link(mesh_obj)

    has_basis = False
    if mesh.shape_keys:
        mesh_obj.shape_key_clear()

    num_vertices = len(all_points)
    zeros = np.zeros((num_vertices, 1), dtype=np.float32)
    # 拼接成 [x, y, 0] 格式
    vertices_3d = np.hstack((all_points, zeros))

    # 2. 准备面数据 (过滤逻辑优化)

    # p_a = all_points[triangles[:, 0]]
    # p_b = all_points[triangles[:, 1]]
    # p_c = all_points[triangles[:, 2]]
    #
    # # 计算叉积绝对值
    # cross_product = np.abs((p_b[:, 0] - p_a[:, 0]) * (p_c[:, 1] - p_a[:, 1]) -
    #                        (p_b[:, 1] - p_a[:, 1]) * (p_c[:, 0] - p_a[:, 0]))

    # 过滤
    # mask = cross_product > 1e-8
    # final_triangles = triangles[mask]
    num_polygons = len(triangles)

    # 3. 批量创建几何体 (foreach_set)
    # 添加空顶点和空多边形/循环
    mesh.vertices.add(num_vertices)
    mesh.polygons.add(num_polygons)
    mesh.loops.add(num_polygons * 3)  # 三角形，所以循环数是面数 * 3

    # Positions and the polygon offsets go in with a memmove when the storage is
    # the layout this expects: the RNA writers cost about 2 ms and 5 ms at 45k
    # triangles where the copy costs a fraction of a millisecond, and the result
    # is the same data either way (checked field by field). It stays a full
    # write - every vertex, every corner - so a changed point order is written.
    vertex_stride = 0
    fast_write = False
    if num_vertices and num_polygons:
        vertex_stride = ((mesh.vertices[1].as_pointer()
                          - mesh.vertices[0].as_pointer()) // 4)
        polygon_stride = mesh.polygons[1].as_pointer() - mesh.polygons[0].as_pointer()
        fast_write = vertex_stride == 3 and polygon_stride == 4
    if fast_write:
        packed_vertices = np.zeros((num_vertices, vertex_stride), dtype=np.float32)
        packed_vertices[:, :3] = vertices_3d
        memmove(mesh.vertices[0].as_pointer(), packed_vertices)
    else:
        mesh.vertices.foreach_set("co", vertices_3d.ravel())
    # 填充拓扑结构
    # loop_start: 0, 3, 6, 9...
    loop_starts = np.arange(0, num_polygons * 3, 3, dtype=np.int32)
    # loop_total: 3, 3, 3, 3...
    loop_totals = np.full(num_polygons, 3, dtype=np.int32)
    # vertex_indices: 直接展平三角形数组
    loop_indices = triangles.ravel().astype(np.int32)

    # A mesh of triangles has loop_start = 3i and loop_total = 3 whatever the
    # point order is, so the arrays that are already there keep them.
    if fast_write:
        # The mesh keeps one array of loop offsets, `count + 1` of them, and
        # reads loop_start and loop_total out of it: for triangles that array is
        # 0, 3, 6, ... 3 * count. Checked on Blender 5.2.2, and the stride check
        # above is what keeps the copy to the layout it was written for.
        memmove(mesh.polygons[0].as_pointer(),
                np.arange(0, num_polygons * 3 + 1, 3, dtype=np.int32))
    else:
        mesh.polygons.foreach_set("loop_start", loop_starts)
        mesh.polygons.foreach_set("loop_total", loop_totals)
    stamp = time.time()
    # mesh.loops.foreach_set("vertex_index", loop_indices) # Very slow!!
    # TODO Not safe!
    first_loop = mesh.loops[0]
    loop_ptr = first_loop.as_pointer()
    int_array = (ctypes.c_int * len(loop_indices))
    dest = int_array.from_address(loop_ptr)
    ctypes.memmove(dest, loop_indices.ctypes.data_as(ctypes.c_char_p),
                   len(loop_indices) * ctypes.sizeof(ctypes.c_int))
    # console_print("mesh8: ", time.time() - start_time)
    # start_time = time.time()

    stamp = _mark("write vertices + polygons + corners", stamp)
    # Kept for the next rebuild's attribute mapping (see above).
    pattern.mesh_triangles = triangles
    # 更新网格
    mesh.update(calc_edges=True)
    _mark("mesh.update(calc_edges=True)", stamp)
    stamp = time.time()
    # The UV is written from the points the mesh was just written from: the one
    # mapped off the mesh this build replaced when there was one to read, and
    # the pattern-space seed otherwise (a first build, or a mesh carrying no UV).
    if map_uv is not None:
        new_uv = map_uv
    else:
        new_uv = seed_pattern_uv(pattern, all_points, uv_scale_value())
    write_vertex_uv(mesh, new_uv, loop_indices)
    _mark("write UVMap", stamp)
    stamp = time.time()
    if pattern.is_mirror:
        mesh_obj.scale.x = -1
    else:
        mesh_obj.scale.x = 1
    mesh_obj.lock_scale = (True, True, True)

    console_print("create_mesh: ", time.time() - start_time)
    _mark("sim props + vertex groups + renderer", stamp)

    sim_props = mesh_obj.qmyi_simulation_props
    if map_vertices is not None:
        sim_props.set_simulation_vertices(map_vertices)
    for key, weights in pin_groups.items():
        if len(weights) == num_vertices:
            sim_props.set_vertex_group_weight(key, weights)

    pattern.mesh_signature = _mesh_signature(pattern, all_points, triangles)
    return mesh_obj

