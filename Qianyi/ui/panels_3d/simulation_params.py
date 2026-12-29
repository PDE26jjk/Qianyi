"""Solver panel: the solver name, its parameter block and the scene capture.

Each parameter group is a child panel with ``DEFAULT_CLOSED``, so the sidebar
shows one collapsed line per group instead of a wall of sliders. Developer
mode adds the engine debug group and the custom key/value list.
"""

import math
import os
import textwrap
import re

import bpy

from ... import declarations
from ...model import solver_presets as library
from ...model.solver_params import parameter_groups, EXPERIMENTAL_SOLVERS, PROTECTED_SOLVERS, CLOTH_CONTROLS
from . import VIEW_3D_PT_qmyi_base

# The declarations are `str` enums: an f-string of the member would print
# "Panels.Solver", so the id is taken from `.value` wherever it is composed.
SOLVER_PANEL_ID = declarations.Panels.Solver.value


class QY_PT_solver(VIEW_3D_PT_qmyi_base):
    bl_category = "Qianyi"
    bl_label = "Solver"
    bl_idname = SOLVER_PANEL_ID

    def draw(self, context):
        layout = self.layout
        solver = context.scene.qmyi.solver

        layout.prop(solver, "solver_name")
        if solver.solver_name == "NeDO" and not os.path.isfile(os.environ.get("QYDP_NEDO_WEIGHTS", "")):
            layout.label(text="NeDO weights not found", icon='ERROR')
        name = library.current(solver)
        saved = solver.saved_presets.get(name) is not None
        row = layout.row(align=True)
        row.label(text="Preset")
        row.menu("QY_MT_solver_presets", text=name, translate=False)
        if saved:
            row.operator("qmyi.solver_delete_preset", text="", icon='TRASH').preset = name
        row = layout.row(align=True)
        op = row.operator("qmyi.solver_save_preset", icon='ADD')
        if saved:
            op.preset = name
        previous = row.row(align=True)
        previous.enabled = bool(solver.previous_preset.payload)
        previous.operator("qmyi.solver_restore", icon='LOOP_BACK')
        row = layout.row(align=True)
        row.operator("qmyi.solver_import_json", icon='IMPORT')
        row.operator("qmyi.solver_export_json", icon='EXPORT')
        row = layout.row(align=True)
        row.operator("qmyi.solver_apply_parameters", icon='PLAY')
        row.operator("qmyi.solver_load_defaults", icon='FILE_REFRESH')
        layout.prop(solver, "apply_on_start")
        if not solver.apply_on_start:
            layout.label(text="External solver settings", icon='INFO')
        layout.prop(solver, "developer_mode")
        if solver.last_applied:
            layout.label(text=solver.last_applied, icon='CHECKMARK')


def _draw_wind(layout, context, solver, specs):
    from ...model.solver_settings import resolve, SettingError
    from ...model.wind import WindError
    if solver.solver_name != "PDNewton":
        layout.label(text="Wind requires PDNewton", icon='INFO')
        return
    layout.prop(solver, "wind_mode", text="")
    try:
        block = resolve(solver)
        mode = block.wind.mode
        if block.wind.origin == "inferred" and mode == "MANUAL":
            layout.label(text="Using saved wind values", icon='INFO')
            layout.operator("qmyi.wind_disable", text="Disable saved wind")
        if mode == "OFF":
            return
        if not solver.apply_on_start:
            layout.label(text="External solver settings", icon='INFO')
        if mode == "BLENDER":
            layout.prop(solver, "wind_object")
            layout.prop(solver, "wind_scale")
            layout.label(text="Global wind only", icon='INFO')
            layout.label(text="No falloff, shielding or field noise")
        sample = block.sample()
        x, y, z = sample.numbers[:3]
        layout.label(text=f"{x:.2f}, {y:.2f}, {z:.2f} m/s", translate=False)
        layout.label(text=f"|v|   {math.hypot(x, y, z):.2f} m/s", translate=False)
    except (SettingError, WindError) as error:
        layout.label(text=str(error), icon='ERROR')
        return
    for spec in specs:  # Draw promoted custom fields through their existing records.
        if spec.name in ("wind_x", "wind_y", "wind_z") and mode != "MANUAL":
            continue
        if spec.name in ("wind_gust", "air_density"):
            layout.separator()
            layout.label(text="Variation" if spec.name == "wind_gust" else "Air properties")
        _control(layout, solver, spec)


def _control(layout, solver, spec):
    legacy = next((entry for entry in solver.custom if entry.key.strip() == spec.name), None)
    if legacy and not solver.is_property_set(spec.name):
        layout.prop(legacy, "value", text=spec.label)
    else:
        layout.prop(solver, spec.name)


def _make_group_panel(group, specs, index):
    """One collapsible sub-panel per parameter group."""

    def draw(self, context):
        solver = context.scene.qmyi.solver
        if group == "Protection":
            self.layout.enabled = solver.solver_name in PROTECTED_SOLVERS
        if group == "Wind":
            _draw_wind(self.layout, context, solver, specs)
            return
        column = self.layout.column(align=True)
        for spec in specs:  # One widget per RNA property.
            if EXPERIMENTAL_SOLVERS:
                from ...model.solver_settings import _supports
                if not _supports(solver.solver_name, spec.name):
                    continue
            _control(column, solver, spec)

    def poll(cls, context):
        if not developer_only:
            return True
        return bool(context.scene.qmyi.solver.developer_mode)

    developer_only = all(spec.developer for spec in specs)
    name = re.sub(r"[^0-9A-Za-z]", "_", group)
    return type(
        f"QY_PT_solver_group_{name}",
        (VIEW_3D_PT_qmyi_base,),
        {
            "bl_idname": f"{SOLVER_PANEL_ID}_group_{index}",
            "bl_label": group,
            "bl_parent_id": SOLVER_PANEL_ID,
            "bl_category": "Qianyi",
            "bl_options": {'DEFAULT_CLOSED'},
            "draw": draw,
            "poll": classmethod(poll),
        },
    )


GROUP_PANELS = tuple(
    _make_group_panel(group, specs, index)
    for index, (group, specs) in enumerate(parameter_groups())
)


class QY_UL_custom_parameter(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        key_column = layout.split(factor=0.55)
        key_column.prop(item, "key", text="", emboss=False)
        key_column.prop(item, "value", text="", emboss=False)


class QY_PT_solver_custom(VIEW_3D_PT_qmyi_base):
    bl_category = "Qianyi"
    bl_label = "Custom"
    bl_parent_id = SOLVER_PANEL_ID
    bl_idname = f"{SOLVER_PANEL_ID}_custom"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return context.scene.qmyi.solver.developer_mode

    def draw(self, context):
        layout = self.layout
        solver = context.scene.qmyi.solver
        layout.template_list("QY_UL_custom_parameter", "", solver, "custom",
                             solver, "custom_index", rows=3)
        row = layout.row(align=True)
        row.operator("qmyi.solver_custom_add", text="Add", icon='ADD')
        row.operator("qmyi.solver_custom_remove", text="Remove", icon='REMOVE')
        layout.label(text="Unknown keys are passed to the engine as-is", icon='INFO')


class QY_PT_solver_debug(VIEW_3D_PT_qmyi_base):
    """Debug switches: the mesh path, and how the editing tools write.

    A Blender panel of its own, next to Solver, and only in developer mode.
    """

    bl_category = "Qianyi"
    bl_label = "Debug"
    bl_idname = "QY_PT_mesh_debug"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return context.scene.qmyi.solver.developer_mode

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene.qmyi, "triangulator")
        if context.scene.qmyi.triangulator in {'2', '3'}:
            layout.prop(context.scene.qmyi, "mesh_workers")
        if context.scene.qmyi.triangulator == '1':
            layout.label(text="gCDT is not stable on every input yet", icon='ERROR')
        layout.prop(context.scene.qmyi, "mesh_profile")
        layout.prop(context.scene.qmyi, "spline_no_handles")
        if context.scene.qmyi.spline_no_handles:
            layout.label(text="a new control point leaves the edge with vector "
                              "handles, so it is not smoothed through it",
                         icon='INFO')


class QY_PT_capture(VIEW_3D_PT_qmyi_base):
    bl_category = "Qianyi"
    bl_label = "Capture"
    bl_idname = declarations.Panels.Capture.value

    def draw(self, context):
        layout = self.layout
        capture = context.scene.qmyi.capture

        layout.prop(capture, "directory")
        layout.prop(capture, "per_scene_subfolder")
        row = layout.row(align=True)
        row.operator("qmyi.capture_scene", icon='FILE_TICK')
        row.operator("qmyi.capture_scene", text="Capture to...", icon='FILEBROWSER').use_dialog = True
        if capture.last_capture:
            layout.label(text=capture.last_capture, icon='CHECKMARK')


class ApplySolverParametersOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_apply_parameters"
    bl_label = "Apply to Engine"
    bl_description = "Send the solver name and this parameter block to the engine module"

    def execute(self, context):
        solver = context.scene.qmyi.solver
        try:
            values = solver.as_dict()
            solver.apply_to_engine()
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f"applied {solver.solver_name} and {len(values)} parameters")
        return {'FINISHED'}


class DisableSavedWindOperator(bpy.types.Operator):
    bl_idname = "qmyi.wind_disable"
    bl_label = "Disable saved wind"
    bl_options = {'UNDO'}

    def execute(self, context):
        context.scene.qmyi.solver.wind_mode = 'OFF'
        return {'FINISHED'}


class RestoreGrabOperator(bpy.types.Operator):
    bl_idname = "qmyi.restore_grab"
    bl_label = "Spring Grab Settings"
    bl_description = "Restore the default spring controls for the next simulation"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        from ...simulation.simulation_manager import simulation_manager
        return (CLOTH_CONTROLS and not simulation_manager.running and
                context.scene.qmyi.solver.solver_name in PROTECTED_SOLVERS)

    def execute(self, context):
        from ...qyapi import sim, QyapiError
        from ...model.solver_params import PARAMETERS
        keys = {"pick_strength", "pick_radius_mm", "pick_omega", "pick_damping", "pick_max_dv"}
        values = {spec.name: spec.default for spec in PARAMETERS if spec.name in keys}
        try:
            sim.configure(parameters=values)
        except QyapiError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ContactPresetOperator(bpy.types.Operator):
    bl_idname = "qmyi.contact_preset"
    bl_label = "Apply Contact Preset"
    bl_description = "Set editable contact defaults for the next protected solver run"
    preset: bpy.props.EnumProperty(items=(("free", "Free", ""), ("strict", "Strict", "")))

    def execute(self, context):
        from ...qyapi import sim, QyapiError
        try:
            current = context.scene.qmyi.solver.solver_name
            sim.configure(preset=self.preset, solver=current if current in EXPERIMENTAL_SOLVERS else None)
        except QyapiError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ContactInspectOperator(bpy.types.Operator):
    bl_idname = "qmyi.contact_inspect"
    bl_label = "Check Mesh Intersections"
    bl_description = "Check the current simulation mesh without stepping or repairing it"

    @classmethod
    def poll(cls, context):
        if context.mode == 'EDIT_MESH':
            cls.poll_message_set("Leave Edit Mode to check the updated mesh")
            return False
        return True

    def execute(self, context):
        from ...qyapi import sim, QyapiError
        from ...simulation.simulation_manager import simulation_manager as manager
        previous = manager.contact_check
        try:
            result = sim.check_intersections(scene=not manager.running and not sim.status()["unsynced"],
                                             _highlight=True)
        except QyapiError as error:
            if previous and "_display" in previous:
                from ...utilities.contact_marks import exit_debug
                exit_debug(context, previous)
            manager.contact_check = None
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        manager.contact_check = result
        context.scene.qmyi.solver.show_intersection_report = True
        if "_colors" in result:
            result["_frame"] = manager.frame_key()
            from ...utilities.contact_marks import highlight
            highlight(context, result, previous)
        self.report({'INFO'} if result["clear"] else {'WARNING'},
                    f"{result['crossings']} edge-face hits, {result['degenerate']} degenerate faces")
        return {'FINISHED'}


class ContactExitDebugOperator(bpy.types.Operator):
    bl_idname = "qmyi.contact_exit_debug"
    bl_label = "Exit Debug View"
    bl_description = "Restore the pattern and viewport display without clearing the check"

    @classmethod
    def poll(cls, context):
        q = context.scene.qmyi
        return q.pattern_display_mode == 'DEBUG' or q.view3d_vertex_colors == 'DEBUG'

    def execute(self, context):
        from ...simulation.simulation_manager import simulation_manager
        from ...utilities.contact_marks import exit_debug
        exit_debug(context, simulation_manager.contact_check or {})
        return {'FINISHED'}


class ContactEditOperator(bpy.types.Operator):
    bl_idname = "qmyi.contact_edit"
    bl_label = "Edit Intersecting Vertices"
    bl_description = "Stop simulation and cache playback and select the marked vertices on QYSim"
    bl_options = {'UNDO'}
    object_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        from ...qyapi import sim
        if context.mode != 'OBJECT':
            cls.poll_message_set("Switch to Object Mode first")
            return False
        if sim._session.unsynced:
            cls.poll_message_set("Sync or discard pending simulation results first")
            return False
        return True

    def execute(self, context):
        import bmesh
        from ...qyapi import sim
        from ...simulation.simulation_manager import simulation_manager as manager
        from ...utilities.contact_marks import edit_signature, exit_debug, snapshot

        hit = manager.contact_check or {}
        target = hit.get("_targets", {}).get(self.object_name)
        obj = context.view_layer.objects.get(self.object_name)
        if (target is None or hit.get("_scene") != context.scene.session_uid
                or obj is None or obj.type != 'MESH' or snapshot(obj) is None
                or not obj.qmyi_simulation_props.is_pattern_mesh):
            self.report({'WARNING'}, "Mesh or frame changed. Check intersections again")
            return {'CANCELLED'}
        indices, signature = target
        mesh = obj.data
        keys = mesh.shape_keys
        key = keys.key_blocks.get("QYSim") if keys else None
        if (not obj.is_editable or not mesh.is_editable or mesh.users - int(mesh.use_fake_user) > 1
                or not key or not keys.is_editable or key.lock_shape or mesh.is_editmode):
            self.report({'WARNING'}, "The pattern needs an editable, single-user mesh and unlocked QYSim")
            return {'CANCELLED'}
        if not obj.visible_get(view_layer=context.view_layer) or obj not in context.selectable_objects:
            self.report({'WARNING'}, "Make this pattern visible and selectable first")
            return {'CANCELLED'}
        if signature != edit_signature(obj):
            self.report({'WARNING'}, "Mesh or frame changed. Check intersections again")
            return {'CANCELLED'}

        if context.screen and context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        # Retire the run before entering Edit Mode. This also drops the stale report.
        sim._begin_pattern_edit(context.scene)
        exit_debug(context, hit)
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        obj.active_shape_key_index = keys.key_blocks.find("QYSim")
        obj.use_shape_key_edit_mode = False
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_mode(type='VERT')
        bpy.ops.mesh.select_all(action='DESELECT')
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        for index in indices:
            vertex = bm.verts[int(index)]
            if vertex.hide:
                vertex.hide_set(False)
            vertex.select_set(True)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
        return {'FINISHED'}


def _edit_buttons(layout, targets):
    for name, (indices, _) in targets:
        button = layout.operator("qmyi.contact_edit", text=f"{name}  ({len(indices)})",
                                 translate=False, icon='EDITMODE_HLT')
        button.object_name = name


class QY_MT_contact_patterns(bpy.types.Menu):
    bl_label = "All Intersecting Patterns"

    def draw(self, context):
        from ...simulation.simulation_manager import simulation_manager
        hit = simulation_manager.contact_check or {}
        _edit_buttons(self.layout, hit.get("_targets", {}).items())


class ContactMemoryOperator(bpy.types.Operator):
    bl_idname = "qmyi.contact_memory"
    bl_label = "Refresh GPU Memory"
    bl_description = "Sample tracked device buffers of the prepared or running solver"

    def execute(self, context):
        from ...qyapi import sim, QyapiError
        from ...simulation.simulation_manager import simulation_manager as manager
        try:
            manager.contact_memory = sim.memory_usage()
            context.scene.qmyi.solver.show_memory_report = True
        except QyapiError as error:
            manager.contact_memory = None
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def _report_toggle(layout, solver, key, action, icon, available):
    row = layout.row(align=True)
    if available:
        row.prop(solver, key, text="", emboss=False,
                 icon='TRIA_DOWN' if getattr(solver, key) else 'TRIA_RIGHT')
    row.operator(action, icon=icon)
    return available and getattr(solver, key)


def draw_contact(layout, context):
    from ...simulation.simulation_manager import simulation_manager as manager
    solver = context.scene.qmyi.solver
    layout.label(text="Contact presets · next run")
    row = layout.row(align=True)
    row.enabled = not manager.running
    row.operator("qmyi.contact_preset", text="Free").preset = "free"
    row.operator("qmyi.contact_preset", text="Strict").preset = "strict"
    switches = layout.column(align=True)
    switches.enabled = solver.solver_name in PROTECTED_SOLVERS and not manager.running
    switches.prop(solver, "planar_dat")
    switches.prop(solver, "pick_spring")
    if CLOTH_CONTROLS and solver.pick_spring:
        switches.operator("qmyi.restore_grab", text="Reset Grab", icon='LOOP_BACK')
        from ...model.solver_params import PARAMETERS
        for spec in PARAMETERS:
            if spec.name in {"pick_strength", "pick_radius_mm", "pick_max_dv"}:
                _control(switches, solver, spec)
        if solver.pick_max_dv < 4.0:
            layout.label(text="Low impulse limit can weaken the grab", icon='INFO')
        if manager.running:
            layout.label(text="Restart simulation to apply grab settings", icon='INFO')
    if solver.solver_name not in PROTECTED_SOLVERS:
        layout.label(text="Choose a solver with contact protection", icon='INFO')
    if solver.solver_name in PROTECTED_SOLVERS and solver.planar_dat:
        layout.label(text="Experimental · separated start", icon='INFO')
    if not solver.apply_on_start:
        layout.label(text="Panel settings disabled", icon='ERROR')
    if manager.running and manager.live_settings is not None:
        active = manager.live_settings.values.get("planar_dat", False)
        layout.label(text="Running with Planar-DAT" if active else "Running without Planar-DAT")
    if manager.contact_stats and manager.contact_stats.get("limited_steps"):
        layout.label(text=f"Clipped steps: {manager.contact_stats['limited_steps']}", icon='INFO')
    if manager.contact_error:
        layout.label(text="Simulation issue", icon='ERROR')
        for message in textwrap.wrap(manager.contact_error, width=38):  # One UI row per line.
            layout.label(text=message, translate=False)
    hit = manager.contact_check
    if _report_toggle(layout, solver, "show_intersection_report", "qmyi.contact_inspect",
                      'VIEWZOOM', hit is not None):
        box = layout.box()
        box.label(text=f"Last check: {hit['crossings']} hits, {hit['degenerate']} degenerate",
                  icon='ERROR' if hit['crossings'] or hit['degenerate'] else 'CHECKMARK')
        if hit.get("objects"):
            box.label(text=" / ".join(hit["objects"]), translate=False)
            box.label(text=f"Edge {hit['edge']} · Face {hit['face']}")
        if "marked_count" in hit:
            box.label(text=f"Marked cloth vertices: {hit['marked_count']}")
            box.operator("qmyi.contact_exit_debug", icon='HIDE_ON')
            targets = hit.get("_targets")
            if targets and "_colors" in hit:
                box.label(text="Edit QYSim")
                column = box.column(align=True)
                _edit_buttons(column, list(targets.items())[:3])
                if len(targets) > 3:
                    column.menu("QY_MT_contact_patterns", icon='DOWNARROW_HLT')
        elif hit.get("crossings"):
            box.label(text="Update Qianyi_DP for highlighting", icon='INFO')
    mem = manager.contact_memory
    if _report_toggle(layout, solver, "show_memory_report", "qmyi.contact_memory",
                      'FILE_REFRESH', mem is not None):
        box = layout.box()
        box.label(text=f"Tracked buffers: {mem['total_bytes']/2**20:.2f} MiB")
        for name, size in sorted(mem["bytes"].items(), key=lambda pair: -pair[1]):  # One UI row per subsystem.
            if size:
                row = box.row()
                row.label(text=name)
                row.label(text=f"{size/2**20:.2f} MiB  {mem['fractions'][name]:.1%}")


def _apply(operator, context, action, *args):
    try:
        action(context.scene.qmyi.solver, *args)
    except (ValueError, RuntimeError, TypeError, OverflowError, OSError) as exc:
        operator.report({'ERROR'}, str(exc))
        return {'CANCELLED'}
    return {'FINISHED'}


class QY_MT_solver_presets(bpy.types.Menu):
    bl_idname = "QY_MT_solver_presets"
    bl_label = "Solver Presets"

    def draw(self, context):
        panel = context.scene.qmyi.solver
        layout = self.layout
        for name in library.BUILTINS:  # One menu operator per built-in.
            layout.operator("qmyi.solver_select", text=name).preset = name
        if panel.saved_presets:
            layout.separator()
            layout.label(text="Saved in this scene")
            for item in panel.saved_presets:  # One button per named scene snapshot.
                layout.operator("qmyi.solver_select", text=item.name, translate=False).preset = item.name


class SelectSolverPreset(bpy.types.Operator):
    bl_idname = "qmyi.solver_select"
    bl_label = "Select Solver Preset"
    bl_options = {'UNDO'}
    preset: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        return library.BUILTINS.get(properties.preset, "Recall saved settings. Restore Previous reverses this switch")

    def execute(self, context):
        return _apply(self, context, library.select, self.preset)


class SaveSolverPreset(bpy.types.Operator):
    bl_idname = "qmyi.solver_save_preset"
    bl_label = "Save Preset"
    bl_description = "Remember the current solver settings in this scene. Save the blend file to keep them"
    bl_options = {'UNDO'}
    preset: bpy.props.StringProperty(name="Name", maxlen=65)
    replace: bpy.props.BoolProperty(name="Replace existing preset", default=False)

    def invoke(self, context, event):
        self.replace = False
        if not self.properties.is_property_set("preset"):
            self.preset = ""
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        return _apply(self, context, library.save, self.preset, self.replace)


class DeleteSolverPreset(bpy.types.Operator):
    bl_idname = "qmyi.solver_delete_preset"
    bl_label = "Delete Saved Preset"
    bl_description = "Remove this saved preset from the scene without changing solver values"
    bl_options = {'UNDO'}
    preset: bpy.props.StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, message=self.preset)

    def execute(self, context):
        return _apply(self, context, library.remove, self.preset)


class RestoreSolverPreset(bpy.types.Operator):
    bl_idname = "qmyi.solver_restore"
    bl_label = "Restore Previous"
    bl_description = "Swap with the settings before the last preset switch, reset or import"
    bl_options = {'UNDO'}

    def execute(self, context):
        return _apply(self, context, library.restore)


class FittingPresetOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_fitting"
    bl_label = "Apply Fitting Preset"
    bl_options = {'UNDO'}

    def execute(self, context):
        return _apply(self, context, library.select, "Fast Fitting")


class LoadSolverDefaultsOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_load_defaults"
    bl_label = "Load Defaults"
    bl_description = "Reset the managed solver controls, enable Apply on start and disable wind"
    bl_options = {'UNDO'}

    def execute(self, context):
        return _apply(self, context, library.select, "Default")


class ImportSolverParametersOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_import_json"
    bl_label = "Import JSON"
    bl_description = "Apply an exported solver snapshot or a flat JSON patch, preserving previous settings"
    bl_options = {'UNDO'}
    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        return _apply(self, context, library.import_file, bpy.path.abspath(self.filepath))


class ExportSolverPreset(bpy.types.Operator):
    bl_idname = "qmyi.solver_export_json"
    bl_label = "Export JSON"
    bl_description = "Export the current solver settings to a portable JSON file"
    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})
    check_existing: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, event):
        self.filepath = "Qianyi-Solver.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.filepath.lower().endswith(".json"):
            self.report({'ERROR'}, "Select a .json file")
            return {'CANCELLED'}
        return _apply(self, context, library.export_file, bpy.path.abspath(self.filepath))



class AddCustomParameterOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_custom_add"
    bl_label = "Add Custom Parameter"

    def execute(self, context):
        context.scene.qmyi.solver.add_custom()
        return {'FINISHED'}


class RemoveCustomParameterOperator(bpy.types.Operator):
    bl_idname = "qmyi.solver_custom_remove"
    bl_label = "Remove Custom Parameter"

    def execute(self, context):
        if not context.scene.qmyi.solver.remove_custom():
            self.report({'WARNING'}, "no custom parameter to remove")
            return {'CANCELLED'}
        return {'FINISHED'}


classes = (
    QY_PT_solver,
    *GROUP_PANELS,
    QY_PT_solver_custom,
    QY_PT_solver_debug,
    QY_PT_capture,
    QY_UL_custom_parameter,
    ApplySolverParametersOperator,
    DisableSavedWindOperator,
    QY_MT_solver_presets,
    SelectSolverPreset,
    SaveSolverPreset,
    DeleteSolverPreset,
    RestoreSolverPreset,
    ExportSolverPreset,
    FittingPresetOperator,
    RestoreGrabOperator,
    ContactPresetOperator,
    ContactInspectOperator,
    ContactExitDebugOperator,
    ContactEditOperator,
    QY_MT_contact_patterns,
    ContactMemoryOperator,
    LoadSolverDefaultsOperator,
    ImportSolverParametersOperator,
    AddCustomParameterOperator,
    RemoveCustomParameterOperator,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
