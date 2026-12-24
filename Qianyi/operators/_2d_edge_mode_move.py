import numpy as np
from bpy.props import FloatVectorProperty, BoolProperty
from bpy.types import Context
from bpy.utils import register_classes_factory

from ..model.pattern import interactive_edit_allowed
from ..model import symmetry as sym, symmetry_edits
from ._2d_symmetry import preview
from ..model.generator import generation_lock
from ..model.geometry import Edge2D, Vertex2D
from ..model.model_data import owner_pattern
from ..utilities.console import console
from ._2d_operator_base import Operator2DBase
from .states.IState import IState
from .states.PointSelectionState import PointPickState
from .states.StatefulOperator import StateOperator, ReturnState
from .. import global_data
from ..declarations import Operators
from ..gizmos.temp_draw_manager import TempDrawManager
from ..gizmos.moving_curve import ProxyPoint
from ..utilities.coords_transform import region2view_coord
from ..utilities.node_tree import get_active_node_tree


def gesture_edges(patterns) -> list:
    """Every edge the gesture draws while it drags, each one once.

    The outline and the internal lines of every Sketch in the selection: an
    internal line is dragged by the same points the outline is, so leaving it
    out showed no preview at all while its points moved. The edges belong to the
    Sketch, so two members of one chain would otherwise draw the same preview
    twice.
    """
    edges = []
    seen = set()
    for pattern in patterns:  # loop: one pattern of the selection
        sketch = pattern.sketch
        if sketch is None:
            continue
        for edge in sketch.all_edges():  # loop: the outline, then the lines' own
            if edge.global_uuid in seen:
                continue
            seen.add(edge.global_uuid)
            edges.append(edge)
    return edges


class NODE_OT_edge_mode_move(Operator2DBase, StateOperator):
    bl_idname = Operators.EdgeElementsMove2D
    bl_label = "edge mode move"
    bl_options = {'BLOCKING', 'GRAB_CURSOR', 'REGISTER', 'UNDO'}

    origin_mouse_location: FloatVectorProperty(size=2, default=(0.0, 0.0), options={"SKIP_SAVE"})
    initialized: BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context: Context):
        if not context.scene.qmyi.edit_mode == "EDGE":
            return False
        project = get_active_node_tree(context)
        if project is not None:
            objs = project.get_selected_objects_by_mode("EDGE", "EDGE_VERTEX")
            # A generated pattern refuses geometry edits; its parameters own its shape.
            if any(generation_lock(project, owner_pattern(obj)) for obj in objs):
                return False
            if len(objs) > 0:
                return True
        return False

    def invoke(self, context, event):
        self.start_view = region2view_coord(context, (event.mouse_region_x, event.mouse_region_y))
        result = super().invoke(context, event)
        # A menu or scripted invocation may already have delivered the final click.
        # A finished operator must never leave a live modal handler behind.
        if result == {'RUNNING_MODAL'}:
            context.window_manager.modal_handler_add(self)
        return result

    def execute(self, context):
        # A move needs a fresh initiating pointer, including when invoked via F3.
        return {'CANCELLED'}

    def setup_state_machine(self, context):
        # console.info("in setup_state_machine")
        context.window.cursor_modal_set("CROSSHAIR")
        self.draw_manager: TempDrawManager = global_data.temp_draw_manager
        self.draw_manager.clear()

        p1state = self.register_state(PointPickState())
        start_point = (0.0, 1e-6)
        self.origin_mouse_location = start_point
        self.initialized = False
        self.project = get_active_node_tree(context)

        move_point_set = set()
        # move_edges = []
        self.moving_curves = []
        self.pattern_set = set()
        self.point_proxys = []
        objs = self.project.get_selected_objects_by_mode("EDGE", "EDGE_VERTEX")
        for obj in objs:
            pattern = owner_pattern(obj)
            if pattern is not None:
                self.pattern_set.add(pattern)
        for obj in objs:
            if isinstance(obj, Edge2D):
                move_point_set.add(obj.vertex0)
                move_point_set.add(obj.vertex1)
            elif isinstance(obj, Vertex2D):
                move_point_set.add(obj)
        self.symmetric = any(sym.enabled(p) for p in self.pattern_set)
        if self.symmetric:
            self.setup_symmetric_move(context, p1state, move_point_set)
            return
        for p in move_point_set:
            p.impacted = True

        for point in move_point_set:
            # console.success(point.path_from_id())
            self.point_proxys.append(ProxyPoint(point))

        for e in gesture_edges(self.pattern_set):
            sp_impacted = False
            for sp in e.spline_points:
                if sp.impacted:
                    sp_impacted = True
                    break
            if (sp_impacted or e.vertex0.impacted or e.vertex1.impacted
                    or e.handle1.impacted or e.handle2.impacted):
                if e.vertex0.impacted or e.vertex1.impacted:
                    mc = self.draw_manager.add_moving_curve_whole(e)
                else:
                    mc = self.draw_manager.add_moving_curve(e)
                self.moving_curves.append(mc)
                e.proxy = mc
            else:
                e.proxy = None
        # console.info(self.moving_curves)
        for p in move_point_set:
            p.impacted = False  # reset
        self.updated = False

        def cb1(_self, _context):
            co = region2view_coord(context, _self.point_position)
            if not self.initialized:
                self.initialized = True
                self.origin_mouse_location = co
                self.origin_pattern_locations = {}
                # The member the gesture started on: its own transform is what
                # converts the pointer's offset into the Sketch's space, so a
                # mirrored instance moves with the mouse instead of against it.
                # The member the gesture started on: the id pass knows which one
                # the pointer was over, and the selection has already made it
                # the active pattern.
                self.drag_pattern = (self.draw_manager.picked_pattern()
                                     or self.project.active_pattern)
                return
            self.updated = True
            loc = list(self.origin_mouse_location)
            offset = list(co)
            offset[0] -= loc[0]
            offset[1] -= loc[1]
            for p in self.point_proxys:
                p.update_offset(offset, self.drag_pattern)
            for mc in self.moving_curves:
                mc.update()
            from ..gizmos.measurements import move
            move(context, co, offset, self.moving_curves, self.drag_pattern)

            context.area.tag_redraw()

        p1state.data_change_cb.append(cb1)

    def setup_symmetric_move(self, context, state, points):
        self.plans = []
        self.error = None
        picked = self.draw_manager.picked_pattern() or self.project.active_pattern
        groups = {}
        for point in points:  # One group per selected Sketch, including linked instances.
            owner = owner_pattern(point)
            if owner is not None:
                groups.setdefault(owner, []).append(point.global_uuid)
        drivers = {}
        gestures = {}
        for p in groups:
            if sym.enabled(p):
                reader = picked if picked and picked.sketch_uuid == p.sketch_uuid else p
                drivers[p] = (reader, sym.cursor_side(reader, sym.axis_of(p), self.start_view))

        def update(pick, ctx):
            view = region2view_coord(ctx, pick.point_position)
            self.plans = []
            self.error = None
            try:
                for p, keys in groups.items():  # Each selected Sketch supplies one preview.
                    if p not in drivers:
                        raise sym.GeometryRefused("Move symmetric and ordinary patterns separately")
                    reader, side = drivers[p]
                    if not side:
                        side = sym.cursor_side(reader, sym.axis_of(p), view)
                        drivers[p] = reader, side
                    delta = (np.asarray(reader.view_to_pattern_pos(view))
                             - reader.view_to_pattern_pos(self.start_view))
                    if p not in gestures:
                        gestures[p] = symmetry_edits.prepare_move(reader, keys, side)
                    self.plans.append(symmetry_edits.move_candidate(gestures[p], delta))
            except sym.GeometryRefused as error:
                self.error = str(error)
                self.plans = []
            preview(self.plans)
            from ..gizmos.measurements import move
            move(ctx, view, np.subtract(view, self.start_view))
            ctx.area.header_text_set(self.error)
            ctx.area.tag_redraw()
        state.data_change_cb.append(update)

    def handle_success(self, context: Context, state):
        if self.symmetric:
            if not self.plans:
                self.report({'WARNING'}, self.error or "Choose a side of the centerline")
                self.return_state = ReturnState.CANCELLED
                return
            for plan in self.plans:  # All candidates were validated before the first write.
                plan.commit()
            return
        if not self.updated:
            self.return_state = ReturnState.CANCELLED
            return
        for p in self.pattern_set:
            checking_edge_points = []
            for e in p.edges:
                checking_points = e.render_points if e.proxy is None else e.proxy.render_points
                checking_edge_points.append(checking_points[:-1])
            checking_edge_points = np.concatenate(checking_edge_points, dtype=np.float32)
            if not interactive_edit_allowed(context, checking_edge_points):
                self.return_state = ReturnState.CANCELLED
                return

        for p in self.point_proxys:
            p.apply_proxy()
        for mc in self.moving_curves:
            mc.apply_moving()
        for p in self.pattern_set:
            # The gesture moves points of one Sketch, and this tool draws the
            # members of that chain while it drags: they have all been showing
            # the moved outline, so all of them have to leave with the new
            # mesh. Both steps are the Sketch's - the write signal and the mesh
            # rebuild reach every pattern that reads it.
            sketch = p.require_sketch()
            sketch.geometry_written()
            sketch.rebuild_meshes()

        self.project.clear_edge_finder()

    def handle_failure(self, context, state: IState):
        self.return_state = ReturnState.CANCELLED

    def fini(self, context: Context):
        if getattr(self, "symmetric", False):
            context.area.header_text_set(None)
        self.draw_manager.clear()
        context.area.tag_redraw()


register, unregister = register_classes_factory((NODE_OT_edge_mode_move,))
