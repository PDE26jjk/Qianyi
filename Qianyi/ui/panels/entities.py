"""Inspect the current mode's selection without sampling or rebuilding meshes."""

from bpy.types import Context

from ... import declarations
from ...model.geometry import Edge2D, Vertex2D
from ...model.internal_line import InternalLine
from ...model.sewing import SewingOneSide
from ...model.sewing_geometry import side_runs
from ...operators._2d_rest_shape import draw_rest
from ...utilities.node_tree import get_active_node_tree
from . import NODE_PT_qmyi_base


def _value(layout, label, value):
    row = layout.row(align=True)
    row.label(text=label)
    right = row.row(align=True)
    right.alignment = 'RIGHT'
    right.label(text=str(value), translate=False)


def _length(edges):
    total = 0.
    for edge in edges:  # The draw cache is stored on each RNA edge.
        # Stitch resampling can mark an unchanged draw curve dirty.
        if edge.length is None:
            return None
        total += edge.length
    return total


def _mm(length):
    return f"{length:.2f} mm" if length is not None else "—"


def _draw_geometry(layout, project, selection):
    edges = [item for item in selection if isinstance(item, Edge2D)]
    points = [item for item in selection if isinstance(item, Vertex2D)]
    if len(selection) > 1:
        if edges:
            _value(layout, "Edges", len(edges))
            _value(layout, "Total length", _mm(_length(edges)))
        if points:
            _value(layout, "Points", len(points))
        return

    item = selection[0]
    parent = item.get_parent()
    sketch = parent.sketch if isinstance(parent, (Edge2D, InternalLine)) else parent
    pattern = project.active_pattern
    if pattern is not None and pattern.sketch == sketch:
        _value(layout, "Pattern", pattern.name)
    if points:
        layout.label(text="Control point" if isinstance(parent, Edge2D) else "Vertex",
                     icon='VERTEXSEL')
        _value(layout, "Local X", _mm(item.co[0]))
        _value(layout, "Local Y", _mm(item.co[1]))
    elif edges:
        internal = isinstance(parent, InternalLine)
        layout.label(text="Internal line" if internal else "Outline", icon='EDGESEL')
        if item.name:
            _value(layout, "Label", item.name)
        kind = {"straight": "Straight", "bezier": "Bézier", "spline": "Spline"}[item.kind]
        row = layout.row()
        row.label(text=kind)
        row.label(text=_mm(_length(edges)), translate=False)
        if internal:
            _value(layout, "Line segments", len(parent.edges))
            if len(parent.edges) > 1:
                _value(layout, "Line length", _mm(_length(parent.edges)))
            layout.label(text="Hole" if parent.is_hole else "Closed line" if parent.is_loop else "Open line")


def _side_length(side):
    if side.pattern is None or not side.spans:
        return None
    total = 0.
    for _, chain, _, travel in side_runs(side):  # Independent directed spans may skip a gap.
        if _length(chain.edges) is None:
            return None
        total += abs(travel)
    return total


def _draw_sewing(layout, selection):
    sides = [side for side in selection if isinstance(side, SewingOneSide)]
    seams = {}
    for side in sides:  # Both selected halves can belong to one seam.
        seam = side.sewing
        if seam is None or len(seam.sides) != 2:
            layout.label(text="Incomplete sewing", icon='ERROR')
            return
        seams[seam.global_uuid] = seam
    if not seams:
        return
    if len(seams) == 1:
        seam = next(iter(seams.values()))
        if seam.name:
            _value(layout, "Sewing", seam.name)
        layout.prop(seam, "color", text="Color")
        lengths = []
        for letter, side in zip(("A", "B"), seam.sides):  # Keep authored side order.
            box = layout.box()
            pattern = side.pattern
            name = pattern.name if pattern else "—"
            box.label(text=f"{letter}   {name}", translate=False,
                      icon='RADIOBUT_ON' if side in sides else 'RADIOBUT_OFF')
            length = _side_length(side)
            lengths.append(length)
            _value(box, "Length", _mm(length))
            _value(box, "Spans", len(side.spans))
            _value(box, "Shortening", f"{side.shortening * 100:.2f}%")
            if side.spans:
                directions = {span.reverse for span in side.spans}
                direction = "Mixed" if len(directions) > 1 else "Reverse" if True in directions else "Forward"
                row = box.row()
                row.label(text="Direction")
                row.label(text=direction)
        a, b = lengths
        if a and b:
            _value(layout, "Ratio B / A", f"{b / a:.3f}")
            difference = round(b - a, 2)
            _value(layout, "Difference B − A", f"{difference:+.2f} mm" if difference else "0.00 mm")
        else:
            layout.label(text="Length unavailable", icon='INFO')
    else:
        _value(layout, "Sewings", len(seams))
    _value(layout, "Selected sides", len(sides))
    row = layout.row()
    row.operator_context = 'EXEC_DEFAULT'
    row.operator(declarations.Operators.SewingReverse2D, text="Reverse selected sides")


def _draw_selection(layout, project, mode):
    selection = project.get_selected_objects_by_mode(mode, strict=False)
    if not selection:
        layout.label(text="Nothing selected", icon='INFO')
    elif mode == 'SEWING':
        _draw_sewing(layout, selection)
        draw_rest(layout, selection)
    elif mode == 'EDGE':
        _draw_geometry(layout, project, selection)
        draw_rest(layout, selection)
    elif len(selection) == 1:
        pattern = selection[0]
        _value(layout, "Pattern", pattern.name)
        _value(layout, "Outline length", _mm(_length(pattern.edges)))
        _value(layout, "Internal lines", len(pattern.internal_lines))
    else:
        _value(layout, "Patterns", len(selection))


class QY_PT_qmyi_entities(NODE_PT_qmyi_base):
    bl_category = "Pattern"
    bl_label = "Entities"
    bl_idname = declarations.Panels.Entities

    def draw(self, context: Context):
        layout = self.layout
        project = get_active_node_tree(context)
        if project is None:
            return
        try:
            _draw_selection(layout, project, context.scene.qmyi.edit_mode)
        except (ReferenceError, ValueError, IndexError):
            # A selected span or point can disappear during a topology edit.
            layout.label(text="Selection unavailable", icon='INFO')
