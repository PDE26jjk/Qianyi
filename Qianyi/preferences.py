"""User-level settings for Qianyi."""

import os

import bpy
from bpy.props import BoolProperty, FloatVectorProperty, IntProperty, StringProperty
from bpy.utils import register_classes_factory

PACKAGE_NAME = __package__
DEFAULT_PREVIEW_COLOR = (1.0, 1.0, 0.0)
DEFAULT_PREVIEW_WIDTH = 7


def preview_line_style(context):
    """Return the shared 2D stroke, including in script-only registrations."""
    addon = context.preferences.addons.get(PACKAGE_NAME)
    prefs = getattr(addon, "preferences", None)
    if prefs is None:
        return (*DEFAULT_PREVIEW_COLOR, 1.0), DEFAULT_PREVIEW_WIDTH
    return (*prefs.preview_line_color, 1.0), prefs.preview_line_width


def _redraw_viewports(self, context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'NODE_EDITOR'}:
                area.tag_redraw()


class QY_OT_VerifyVertexGroups(bpy.types.Operator):
    bl_idname = "qmyi.verify_vertex_groups"
    bl_label = "Verify Vertex Group Acceleration"
    bl_description = "Test sparse vertex group reads on an isolated mesh and save the result locally"

    def execute(self, context):
        from .model import _pin_validation
        ok = _pin_validation.initialize(manual=True)
        self.report({'INFO'} if ok else {'WARNING'}, _pin_validation.status_label())
        return {'FINISHED'}


class QianyiPreferences(bpy.types.AddonPreferences):
    bl_idname = PACKAGE_NAME

    smooth_strokes: BoolProperty(
        name="Smooth 2D Lines and Points", default=True, update=_redraw_viewports,
    )
    show_measurements: BoolProperty(
        name="Show Measurements", default=True, update=_redraw_viewports,
    )
    measurement_font_size: IntProperty(
        name="Label Size", default=12, min=8, max=28, update=_redraw_viewports,
    )
    measurement_precision: IntProperty(
        name="Decimal Places", default=1, min=0, max=3, update=_redraw_viewports,
    )

    preview_line_color: FloatVectorProperty(
        name="Preview Line Color", subtype='COLOR_GAMMA', size=3,
        default=DEFAULT_PREVIEW_COLOR, min=0.0, max=1.0, update=_redraw_viewports,
    )
    preview_line_width: IntProperty(
        name="Preview Width (px)", default=DEFAULT_PREVIEW_WIDTH,
        min=1, max=32, update=_redraw_viewports,
    )

    show_vr_panel: BoolProperty(
        name="Show QYVR Panel",
        default=False,
        update=_redraw_viewports,
    )

    components_path: StringProperty(
        name="Component Folders",
        subtype="DIR_PATH",
        description="Folders with pattern component modules (*.py declaring COMPONENT_ID); "
                    "separate several folders with the platform path separator",
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "smooth_strokes")
        row = layout.row(align=True)
        row.prop(self, "show_measurements")
        row.prop(self, "measurement_font_size")
        row.prop(self, "measurement_precision")
        row = layout.row(align=True)
        row.label(text="2D Preview Lines")
        row.prop(self, "preview_line_color", text="")
        row.prop(self, "preview_line_width")
        if bpy.app.build_options.xr_openxr:
            layout.prop(self, "show_vr_panel")
        from .model import _pin_validation
        box = layout.box()
        box.label(text=_pin_validation.status_label(), icon="INFO")
        box.operator(QY_OT_VerifyVertexGroups.bl_idname, icon="FILE_REFRESH")
        layout.label(text="Pattern components")
        layout.prop(self, "components_path")
        layout.label(text=f"Several folders: separate them with '{os.pathsep}'")
        layout.operator("qmyi.reload_components", icon="FILE_REFRESH")


def component_paths() -> list[str]:
    """The folders configured in the preferences, or an empty list."""
    try:
        addon = bpy.context.preferences.addons.get(PACKAGE_NAME)
        preferences = getattr(addon, "preferences", None)
        if preferences is None:
            return []
        raw = preferences.components_path or ""
    except Exception:
        return []
    return [piece.strip() for piece in raw.split(os.pathsep) if piece.strip()]


register, unregister = register_classes_factory((QY_OT_VerifyVertexGroups, QianyiPreferences))
