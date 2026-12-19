"""Selection-scoped editing of signed folds and rest-length changes."""

import math

from bpy.props import BoolProperty, EnumProperty, FloatProperty
from bpy.types import Operator
from bpy.utils import register_classes_factory
from bpy.app.translations import pgettext_iface as tr

from ..model.geometry import Edge2D
from ..model.internal_line import InternalLine
from ..model.sewing import SewingOneSide
from ..utilities.node_tree import get_active_node_tree


def _selection(context):
    project = get_active_node_tree(context)
    mode = context.scene.qmyi.edit_mode
    if project is None or mode not in ('EDGE', 'SEWING'):
        return []
    return project.get_selected_objects_by_mode(mode, strict=False)


def _values(items, field):
    if field == "fold_angle" and isinstance(items[0], SewingOneSide):
        return {side.sewing.fold_angle for side in items if side.sewing is not None}
    return {getattr(item, field) for item in items}


def _internal(edge):
    parent = edge.get_parent()
    return isinstance(parent, InternalLine) and not parent.is_hole


def draw_rest(layout, items):
    if not items:
        return
    edges = all(isinstance(item, Edge2D) for item in items)
    if not edges and not all(isinstance(item, SewingOneSide) for item in items):
        return
    box = layout.box()
    if edges:
        sketches = {e.sketch for e in items}
        count = sum(len(sk.reading_patterns()) for sk in sketches)
        box.label(text=tr("Affected patterns") + f"   {count}", translate=False)
        if any(sk.symmetry_axis != 'OFF' for sk in sketches):
            box.label(text="Includes symmetric edges", icon='MOD_MIRROR')
    else:
        box.label(text="Fold on seam")
        box.label(text="Shorten selected sides")
    if not edges or all(_internal(e) for e in items):
        _button(box, items, "fold_angle", "Fold angle")
    _button(box, items, "shortening", "Shortening")


def _button(layout, items, field, label):
    values = _values(items, field)
    text = tr("Mixed")
    if len(values) == 1:
        value = next(iter(values))
        text = f"{math.degrees(value):.2f}°" if field == "fold_angle" else f"{100 * value:.2f}%"
    row = layout.row(align=True)
    row.label(text=label)
    row.operator_context = 'INVOKE_DEFAULT'
    op = row.operator("qmyi.edit_rest_shape", text=text, translate=False)
    op.field = field


class QY_OT_edit_rest_shape(Operator):
    """Set the material target, keeping the paper outline and stitch grid"""

    bl_idname = "qmyi.edit_rest_shape"
    bl_label = "Edit Rest Shape"
    bl_options = {'UNDO'}

    field: EnumProperty(items=[("fold_angle", "Fold angle", ""),
                               ("shortening", "Shortening", "")], options={'HIDDEN', 'SKIP_SAVE'})
    degrees: FloatProperty(name="Fold angle (°)", min=-180., max=180., precision=2, options={'SKIP_SAVE'})
    percent: FloatProperty(name="Shortening (%)", soft_min=-50., soft_max=50., precision=3,
                           options={'SKIP_SAVE'})
    whole_line: BoolProperty(name="Apply to entire internal line", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        items = _selection(context)
        return bool(items) and (all(isinstance(item, Edge2D) for item in items)
                                or all(isinstance(item, SewingOneSide) for item in items))

    def invoke(self, context, event):
        items = _selection(context)
        if not items:
            return {'CANCELLED'}
        self.targets = tuple(item.global_uuid for item in items)
        self.lines = all(isinstance(e, Edge2D) and isinstance(e.get_parent(), InternalLine) for e in items)
        values = _values(items, self.field)
        self.mixed = len(values) > 1
        if len(values) == 1:
            current = next(iter(values))
            self.degrees = math.degrees(current) if self.field == "fold_angle" else 0.
            self.percent = current * 100 if self.field == "shortening" else 0.
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        col = self.layout.column()
        if self.field == "shortening" and int(context.scene.qmyi.solver.constitutive_model_planar) == 1:
            col.label(text="FEM averages changes over triangle edges", icon='INFO')
        if self.mixed:
            col.label(text="Replace mixed values", icon='INFO')
        if self.field == "fold_angle":
            col.prop(self, "degrees")
            col.label(text="Positive folds toward the material front")
        else:
            col.prop(self, "percent")
            col.label(text="Positive shortens, negative lengthens")
        if self.lines:
            col.prop(self, "whole_line")

    def execute(self, context):
        from ..qyapi import _rest, QyapiError
        items = _selection(context)
        if hasattr(self, "targets") and tuple(item.global_uuid for item in items) != self.targets:
            self.report({'ERROR'}, "Selection changed")
            return {'CANCELLED'}
        value = math.radians(self.degrees) if self.field == "fold_angle" else self.percent / 100.
        try:
            changed = _rest.edit_selection(items, self.field, value, self.whole_line)
        except QyapiError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        if not changed:
            return {'CANCELLED'}
        context.area.tag_redraw()
        return {'FINISHED'}


register, unregister = register_classes_factory((QY_OT_edit_rest_shape,))
