import bpy
from bpy.props import FloatVectorProperty
from bpy.utils import register_classes_factory, register_class
from mathutils import Vector

from .states.IState import IState
from ..utilities.node_tree import get_active_node_tree
from ..utilities.coords_transform import region2view_coord
from ..gizmos.temp_draw_manager import TempDrawManager
from .. import global_data
from .states.PointSelectionState import PointPickState
from ..declarations import Operators, Panels
from .states.StatefulOperator import StateOperator, ReturnState
from bpy.types import Operator, Context


class NODE_OT_add_poly(Operator, StateOperator):
    """Pick opposite corners of a new rectangular pattern"""
    bl_idname = Operators.AddPoly
    bl_label = "Rectangle Pattern"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context: Context):
        return get_active_node_tree(context) is not None

    def setup_state_machine(self, context):
        from ..model.qianyi_data import ensure_edit_mode
        ensure_edit_mode(context, "PATTERN")
        context.window.cursor_modal_set("CROSSHAIR")
        context.window_manager.modal_handler_add(self)
        self.draw_manager: TempDrawManager = global_data.temp_draw_manager
        self.draw_manager.clear()

        p1state = self.register_state(PointPickState())
        self.rect = None

        def cb1(_self, _context):
            self.rect = self.draw_manager.add_Rect()
            co = region2view_coord(context, _self.point_position)
            self.rect.set_p1(co)
            self.rect.set_p2(co)

        p1state.succeed_cb.append(cb1)

        p2state = self.register_state(PointPickState())

        def cb2(_self, _context):
            self.rect.set_p2(region2view_coord(context, _self.point_position))
            from ..gizmos.measurements import rectangle
            rectangle(context, self.rect)
            context.area.tag_redraw()

        p2state.data_change_cb.append(cb2)

        self.define_transition(p1state, p2state)

    def handle_success(self, context: Context, state):
        node_tree = get_active_node_tree(context)
        a, b = self.rect.p1, self.rect.p2
        if node_tree is None or a.x == b.x or a.y == b.y:
            self.return_state = ReturnState.CANCELLED
            return

        p = node_tree.add_pattern()
        try:
            for co in (self.rect.l1.p1, self.rect.l1.p2, self.rect.l3.p1, self.rect.l3.p2):
                p.add_vertex(co)
            for i in range(4):
                p.add_edge(i, (i + 1) % 4, update=False)
            p.ensure_edge_ccw()
            p.generate_mesh()
        except Exception:
            node_tree.remove_patterns([p], expand_groups=False)
            raise

    def handle_failure(self, context, state: IState):
        self.return_state = ReturnState.CANCELLED

    def fini(self, context: Context):
        self.draw_manager.clear()
        context.area.tag_redraw()


_register, _unregister = register_classes_factory((NODE_OT_add_poly,))


def register():
    _register()


def unregister():
    _unregister()
