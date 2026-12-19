import numpy as np
from bpy.props import FloatVectorProperty, BoolProperty
from bpy.types import Context
from bpy.utils import register_classes_factory

from ..utilities.cubic_spline import get_handles_after_split, compute_split_handles
from ..utilities.geometric_operation import split_bezier
from ..model import pattern_geometry as geometry
from ..model.pattern import Pattern, chain_of_edge, interactive_edit_allowed
from ..model.generator import refuse_generated_edit
from ..model.qianyi_data import ensure_edit_mode
from ..utilities.console import console
from ._2d_operator_base import Operator2DBase
from .. import global_data
from ..declarations import Operators
from ..gizmos.temp_draw_manager import TempDrawManager
from ..gizmos.moving_curve import ProxyPoint, TempPoint
from ..utilities.coords_transform import region2view_coord
from ..utilities.node_tree import get_active_node_tree


class NODE_OT_add_vertex(Operator2DBase):
    bl_idname = Operators.AddVertex2D
    bl_label = "add vertex"
    bl_options = {'BLOCKING', 'GRAB_CURSOR', 'REGISTER', 'UNDO'}

    origin_mouse_location: FloatVectorProperty(size=2, default=(0.0, 0.0), options={"SKIP_SAVE"})
    initialized: BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context: Context):
        # The mode is not part of the poll: `invoke` puts the editor into this
        # tool's mode, so picking the tool is enough to use it.
        project = get_active_node_tree(context)
        if project is not None and project.nearest_point is not None:
            return True
        return False

    def invoke(self, context, event):
        ensure_edit_mode(context, "EDGE", "ADD_VERTEX")
        qmyi = context.scene.qmyi

        project = get_active_node_tree(context)

        # The finder's snapshot carries the outline and every internal line, and it
        # answers with the edge nearest the pointer rather than the one it is
        # exactly on: a click near a thin line is what this tool has to work with.
        try:
            pattern, edge, add_point_pos, t = project.get_nearest_point_data()
        except (ValueError, KeyError) as refused:
            # Nothing is near the pointer, or the snapshot names something the
            # geometry no longer has: refuse rather than raise out of the tool.
            console.info("add vertex: no edge under the pointer:", refused)
            return {'CANCELLED'}
        if refuse_generated_edit(self, project, pattern):
            return {'CANCELLED'}
        # The chain the edge belongs to: the outline, or the internal line it is
        # a piece of. The split writes into that chain, and both answer the same
        # way, so the rest of this tool does not care which one it is.
        owner, edge_index = chain_of_edge(pattern, edge)
        if owner is None:
            console.info("add vertex: that edge is not part of this pattern")
            return {'CANCELLED'}
        chain_edges = owner.edges
        edge_points = [p.co for p in edge.spline_points]
        q = np.array((edge.vertex0.co, *edge_points, edge.vertex1.co))
        old_t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        old_t /= old_t[-1]
        insert_at = np.searchsorted(old_t, t, side='right')
        insert_at_final = max(0, min(len(edge.spline_points), insert_at - 1))
        # console.info(old_t, t, insert_at)
        left_idx = max(0, insert_at - 1)
        right_idx = min(len(q) - 1, insert_at)

        def dist_sqr(p1, p2):
            return (p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2

        # Check if new point too close to old points.
        eps = 1  # mm^2
        # console.info(add_point_pos, edge.vertex0.co, edge.vertex1.co)
        # console.info(dist_sqr(add_point_pos, edge.vertex0.co), dist_sqr(add_point_pos, edge.vertex1.co))
        points_to_check = [edge.vertex0.co, edge.vertex1.co, q[left_idx], q[right_idx]]
        for point in points_to_check:
            if dist_sqr(add_point_pos, point) < eps:
                def draw(self, context):
                    self.layout.label(text="points too close together!")

                context.window_manager.popup_menu(draw, title="Error", icon='ERROR')
                return {'CANCELLED'}

        draw_manager: TempDrawManager = global_data.temp_draw_manager
        draw_manager.clear()
        if pattern.sketch.symmetry_axis != 'OFF':
            from ._2d_symmetry import insert
            return insert(self, pattern, edge, add_point_pos)

        mc1 = draw_manager.add_moving_curve(edge)
        mc2 = draw_manager.add_moving_curve(edge)
        # Check if intersected when add new point
        temp_point = TempPoint(add_point_pos)
        handle_a = handle_b = handle_c = handle_d = temp_point
        h1 = edge.vertex0.co if edge.handle1_type == "VECTOR" else edge.handle1.co
        h2 = edge.vertex1.co if edge.handle2_type == "VECTOR" else edge.handle2.co

        is_straight_line = edge.handle1_type == "VECTOR" and edge.handle2_type == "VECTOR"
        is_bz = len(edge.spline_points) == 0
        if is_bz:
            if not is_straight_line:
                q = np.array([edge.vertex0.co, edge.handle1.co, edge.handle2.co, edge.vertex1.co])
                split_point, left_curve, right_curve = split_bezier(q, t)
                p0, m0, m3, m5 = left_curve
                m5, m4, m2, p3 = right_curve
                console.debug(f"nearst_point:{add_point_pos}, split_point: {split_point},")
                handle_a, handle_b, handle_c, handle_d = TempPoint(m0), TempPoint(m3), TempPoint(m4), TempPoint(m2)
        else:
            handle_a_co, handle_d_co = get_handles_after_split(old_t, q, h1, h2, t)
            handle_b_co, handle_c_co = compute_split_handles(old_t, q, t,
                                                             None if edge.handle1_type == "VECTOR" else h1,
                                                             None if edge.handle2_type == "VECTOR" else h2)
            handle_a, handle_b, handle_c, handle_d = (TempPoint(handle_a_co), TempPoint(handle_b_co),
                                                      TempPoint(handle_c_co), TempPoint(handle_d_co))

        if not is_straight_line:
            mc1.handle2_type = "VECTOR"
            mc2.handle1_type = "VECTOR"
        mc1.vertex1 = temp_point
        mc1.handle1 = handle_a
        mc1.handle2 = handle_b
        mc2.vertex0 = temp_point
        mc2.handle1 = handle_c
        mc2.handle2 = handle_d
        console.debug("insert_at_final",insert_at_final)
        if not is_bz:
            mc2.spline_points = mc1.spline_points[insert_at_final:]
            mc1.spline_points = mc1.spline_points[:insert_at_final]

        mc1.update()
        mc2.update()
        # The chain the edge belongs to is what the crossing test reads, with the
        # two pieces this split would write standing in for the edge they replace:
        # a piece of an internal line is judged as part of that open chain, not
        # against the outline it is not on.
        checking_edge_points, closed = pattern.chain_check_points(
            owner, edge_index, [mc1.render_points, mc2.render_points])
        if checking_edge_points is None or not interactive_edit_allowed(
                context, checking_edge_points, is_loop=closed):
            draw_manager.clear()
            return {'CANCELLED'}

        draw_manager.clear()
        spline_points_size = len(edge.spline_points)
        console.debug("old edge:", edge.vertex0.co, edge.vertex1.co, [p.co for p in edge.spline_points])
        # One Sketch per instance chain: the split is written once. This pattern
        # meshes from it now; the other readers of the Sketch were marked by the
        # write and rebuild when a consumer asks them for a mesh.
        # The seam ends that sit on the edge being split are read before the
        # write: after it the old edge is only the left half, and a seam that
        # still named it with 0 -> 1 would silently lose the right half.
        old_edge_uuid = int(edge.global_uuid)
        original_points = np.asarray(edge.render_points, dtype=np.float64)
        original_length = float(
            np.linalg.norm(np.diff(original_points, axis=0), axis=1).sum())
        piece_lengths = [t * original_length,
                         max(original_length - t * original_length, 0.0)]
        ends = geometry._sewing_ends_on(pattern, [(old_edge_uuid, original_points)])

        v_index = pattern.add_vertex(temp_point.co)
        # Adding to a collection retires every wrapper it handed out before, so
        # each edge is read back by its place after the write that moved it: the
        # old edge is written before the new one exists, and both are read again
        # after that.
        e = chain_edges[edge_index]
        old_end = int(e.vertex_index[1])
        old_end_type = e.handle2_type
        e.handle1.co = handle_a.co
        e.handle2.co = handle_b.co
        handle_type = "ALIGNED" if not is_straight_line else "VECTOR"
        new_edge = owner.add_edge(v_index, old_end,
                                    control1=handle_c.co, control2=handle_d.co,
                                    handle1_type=handle_type, handle2_type=old_end_type,
                                    update=False)
        new_edge.copy_rest(chain_edges[edge_index])
        if not is_bz:
            e = chain_edges[edge_index]
            new_edge = chain_edges[len(chain_edges) - 1]
            for i in range(insert_at_final, spline_points_size):
                point = new_edge.spline_points.add()
                point.get_temp_data()
                point.co = e.spline_points[i].co
            for i in range(insert_at_final, spline_points_size).__reversed__():
                # The identity goes before the point does: the map would
                # otherwise answer for a control point that is no longer there,
                # and a pick or a hover would read the memory it freed.
                e.spline_points[i].forget_uuid()
                e.spline_points.remove(i)
            # Both collections were rewritten, and adding or removing retires the
            # wrappers they handed out before: the map has to name the ones they
            # hold now, or a pick cannot read the control points back.
            pattern.refresh_collection_uuid(e.spline_points)
            pattern.refresh_collection_uuid(new_edge.spline_points)

        e = chain_edges[edge_index]
        e.handle2_type = handle_type
        e.vertex_index[1] = v_index
        if edge_index + 2 != len(chain_edges):
            chain_edges.move(len(chain_edges) - 1, edge_index + 1)
        pattern.refresh_collection_uuid(pattern.vertices)
        pattern.refresh_collection_uuid(chain_edges)

        # Every write is done, so the curves have to be sampled again: the new
        # edge was sampled by the write that created it, before it was given
        # the control points it carries now, and would stay cached as a
        # straight line without this.
        sketch = pattern.require_sketch()
        sketch.geometry_written()
        # The seam ends move onto the piece that holds the place they were
        # drawn at, and both patterns of every seam that moved are signalled.
        if ends:
            pieces = {old_edge_uuid: geometry._piece_table_on(
                chain_edges, edge_index, piece_lengths)}
            geometry._remap_sewing_ends_on(pattern, ends, pieces)
            geometry._mark_sewings(pattern, ends)
        # One Sketch serves the whole instance chain, so the new point is one
        # edit for every member: the Sketch builds each of their meshes.
        sketch.rebuild_meshes()
        # The outline changed, so the finder the tools snap against is stale:
        # without this the next click snaps to the shape that used to be there,
        # and its offsets no longer fit the edges the pattern has now.
        project.clear_edge_finder()
        # What the new point leaves behind: it is the selection, so the move tool
        # that runs next acts on it, and the member the click was made on becomes
        # the active pattern, so that move knows which member's transform to use -
        # a mirrored instance carries the same point in a space of its own.
        project.selected_vertices.clear()
        project.selected_edges.clear()
        project.set_active_pattern(pattern)
        p = pattern.vertices[v_index]
        # p.get_temp_data()
        v = project.selected_vertices.add()
        v.uuid = p.global_uuid
        return {'FINISHED'}


register, unregister = register_classes_factory((NODE_OT_add_vertex,))
