"""The GC library panel: browse the pattern components and add one to the project."""

import os

import bpy
from bpy.types import Context

from ...declarations import Operators, Panels
from ...patternlib import registry
from . import gc_cache
from ...utilities.node_tree import get_active_node_tree
from . import NODE_PT_qmyi_base

def action(layout, mode, label, key="", icon="NONE", depressed=False):
    op = layout.operator("qmyi.project_component", text=label, icon=icon, depress=depressed)
    op.action, op.key = mode, key


def columns(width):
    return max(1, min(6, int(width // 105)))


def _infos(project):
    try:
        records = [registry.ComponentInfo(r["id"], r["label"], r["category"], r["source"],
                                          r["description"], r["version"], r["params"])
                   for r in gc_cache.catalog(project)]
        return records + registry.infos()
    except Exception as error:
        return str(error)


def _filtered(project, infos):
    """Components matching the search box and the category filter."""
    text = (project.library_filter or "").strip().lower()
    category = project.library_category
    shown = []
    # Deliberate Python loop: this walks a list of records to build a filtered
    # list of records, not a numeric array.
    for info in infos:
        scope = project.library_scope
        origin = info.component_id.split(":")[0] if ":" in info.component_id else (
            "BUILTIN" if info.source == "builtin" else "PERSONAL")
        if scope != "ALL" and scope != origin:
            continue
        if category != "ALL" and info.category.upper() != category:
            continue
        haystack = " ".join((info.label, info.category, info.description,
                             info.component_id, " ".join(info.params))).lower()
        if text and text not in haystack:
            continue
        shown.append(info)
    return shown


class QY_PT_gc_library(NODE_PT_qmyi_base):
    bl_category = "GC Library"
    bl_label = "GC Library"
    bl_idname = Panels.GcLibrary
    bl_order = 0

    def draw(self, context: Context):
        layout = self.layout
        project = get_active_node_tree(context)
        if project is None:
            layout.label(text="No project editing")
            return

        records = {r["id"]: r for r in gc_cache.catalog(project)}
        infos = _infos(project)
        count = columns(context.region.width / context.preferences.system.ui_scale)
        toolbar = layout.row(align=True)
        action(toolbar, "bind", "Bind Library", icon="FILE_FOLDER")
        action(toolbar, "refresh", "", icon="FILE_REFRESH")
        if project.component_libraries:
            action(toolbar, "thumbnails", "", icon="IMAGE_DATA")
        scopes = layout.row(align=True)
        for scope, label in (("ALL", "All"), ("BUILTIN", "Built-in"), ("PERSONAL", "Personal")):
            action(scopes, "scope", label, scope, depressed=project.library_scope == scope)
        for binding in project.component_libraries:  # Each binding has separate recovery actions.
            box = layout.box()
            row = box.row(align=True)
            action(row, "scope", binding.label, binding.name, "ASSET_MANAGER",
                   project.library_scope == binding.name)
            action(row, "folder", "", binding.name, "FILE_FOLDER")
            action(row, "relink", "", binding.name, "LINKED")
            if project.library_scope == binding.name or not records:
                box.label(text=binding.root)
                item = next((r for r in records.values() if r["library"] == binding.name), None)
                if not item:
                    action(box, "refresh", "Refresh catalog", icon="FILE_REFRESH")
                elif item["status"] == "ready":
                    action(box, "revoke", "Trusted this session", binding.name, "CHECKMARK")
                elif item["status"] == "untrusted":
                    action(box, "trust", "Trust folder...", binding.name, "LOCKED")
                else:
                    box.label(text=item["status"], icon="ERROR")
        if isinstance(infos, str):
            layout.label(text=f"Pattern library error: {infos}", icon="ERROR")
            return

        self._draw_filters(layout, project)
        reload_row = layout.row(align=True)
        reload_row.operator(Operators.ReloadComponents, text="Refresh Installed", icon="FILE_REFRESH")
        reload_errors = registry.errors()
        if reload_errors:
            box = layout.box()
            box.label(text=f"{len(reload_errors)} component file(s) failed to load",
                      icon="ERROR")
            # Deliberate Python loop: one row per failing file.
            for entry in reload_errors[:5]:
                box.label(text=f"{os.path.basename(entry['path'])}: {entry['error'][:60]}")

        shown = _filtered(project, infos)
        if not shown:
            layout.label(text="No component matches the filter")
        else:
            grid = layout.grid_flow(row_major=True, columns=count,
                                    even_columns=True, align=True)
            # Deliberate Python loop: one grid cell per component; every cell is
            # drawn as its own set of UI widgets.
            for info in shown:
                cell = grid.column(align=True)
                item = records.get(info.component_id)
                icon_id = gc_cache.icon(gc_cache.key(project, item) if item else info.component_id)
                if icon_id:
                    cell.template_icon(icon_value=icon_id, scale=3.0)
                else:
                    cell.label(text="", icon="MESH_GRID")
                cell.operator(Operators.SelectLibraryComponent,
                              text=info.label).component_id = info.component_id
                if info.source != "builtin":
                    cell.label(text=info.source, icon="FILE_SCRIPT")
                    if item and (item["pending"] or item["status"] != "ready"):
                        cell.label(text="Update" if item["pending"] else item["status"], icon="INFO")

        self._draw_details(layout, project, infos)
        self._draw_generators(layout, project)

    def _draw_filters(self, layout, project):
        row = layout.row(align=True)
        row.prop(project, "library_filter", text="", icon="VIEWZOOM")
        row.prop(project, "library_category", text="")

    def _draw_details(self, layout, project, infos):
        box = layout.box()
        selected = next((info for info in infos
                         if info.component_id == project.library_component_id), None)
        if selected is None:
            box.label(text="Select a component to see its details")
            return
        header = box.row(align=True)
        header.label(text=selected.label, icon="MESH_GRID")
        header.label(text=selected.category)
        record = next((r for r in gc_cache.catalog(project) if r["id"] == selected.component_id), None)
        if record:
            box.label(text=record["source"] + " / " + record["file"], icon="FILE_SCRIPT")
            box.label(text=record["path"])
            if record["status"] != "ready":
                box.label(text=record["status"], icon="INFO")
                if record["status"] == "untrusted":
                    action(box, "trust", "Trust folder...", record["library"], "LOCKED")
                return
            if "error" in record:
                box.label(text=record["error"], icon="ERROR")
            count = sum(g.component_id == selected.component_id for g in project.generators)
            if record["pending"]:
                box.label(text="New revision on disk", icon="INFO")
            action(box, "apply", f"Update all linked ({count})...", selected.component_id, "FILE_REFRESH")
        if selected.description:
            box.label(text=selected.description)
        column = box.column(align=True)
        # Deliberate Python loop: one row per parameter, drawn as UI widgets.
        for key, spec in selected.params.items():
            row = column.row(align=True)
            unit = spec.get("unit", "")
            bounds = ""
            if "min" in spec or "max" in spec:
                bounds = f"[{spec.get('min', '-')} .. {spec.get('max', '-')}]"
            row.label(text=str(spec.get("label", key)))
            row.label(text=f"{spec.get('default')} {unit}".strip())
            row.label(text=bounds)
        box.operator(Operators.AddGenerator, text="Add to Project",
                     icon="ADD").component_id = selected.component_id

    def _draw_generators(self, layout, project):
        layout.separator()
        layout.label(text=f"Generators in this project: {len(project.generators)}")
        row = layout.row()
        row.template_list("QY_UL_GeneratorList", "", project, "generators",
                          project, "active_generator_index", rows=4)


class QY_UL_GeneratorList(bpy.types.UIList):

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text="", icon="MODIFIER")
        row.prop(item, "name", emboss=False, text="")


class QY_PT_gc_generator_property(NODE_PT_qmyi_base):
    bl_parent_id = Panels.GcLibrary
    bl_idname = Panels.GcGeneratorProperty
    bl_label = "Parameters"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 1

    def draw(self, context: Context):
        layout = self.layout
        project = get_active_node_tree(context)
        if project is None:
            return
        index = project.active_generator_index
        if not (0 <= index < len(project.generators)):
            layout.label(text="No generator selected")
            return
        generator = project.generators[index]
        column = layout.column(align=True)
        column.label(text=generator.name, icon="MODIFIER")
        if ":" in generator.component_id:
            record = next((r for r in gc_cache.catalog(project) if r["id"] == generator.component_id), None)
            if record:
                column.label(text=record["source"] + " / " + record["label"])
            else:
                action(column, "refresh", "Refresh source", icon="FILE_REFRESH")
        # Deliberate Python loop: one widget per parameter of this generator.
        for param in generator.params:
            row = column.row(align=True)
            if param.kind == "bool":
                row.prop(param, "value_bool", text=param.label)
            elif param.kind == "int":
                row.prop(param, "value_int", text=param.label)
            elif param.kind == "text":
                row.prop(param, "value_text", text=param.label)
            else:
                row.prop(param, "value_float", text=param.label)
            if param.unit:
                row.label(text=param.unit)
        if generator.last_error:
            column.label(text=generator.last_error, icon="ERROR")
        column.separator()
        if ":" in generator.component_id:
            if record and record["placement"] is not False and record["status"] == "ready":
                action(column, "arrange", "Initial 3D layout...", str(generator.global_uuid), "ORIENTATION_GLOBAL")
            elif record and record["status"] == "untrusted":
                action(column, "trust", "Trust folder...", record["library"], "LOCKED")
            action(column, "simulate", "Simulate scene...", icon="PLAY")
        column.operator(Operators.DetachGenerator, icon="UNLINKED")
