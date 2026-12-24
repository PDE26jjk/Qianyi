"""Operators for parametric pattern generators."""

import bpy
from bpy.props import StringProperty
from bpy.utils import register_classes_factory

from .. import generators
from .. import preferences
from ..declarations import Operators
from ..patternlib import registry
from ..utilities.node_tree import get_active_node_tree


class QY_OT_AddGenerator(bpy.types.Operator):
    bl_idname = Operators.AddGenerator
    bl_label = "Add Generator"
    bl_description = "Add this pattern generator to the project"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    component_id: StringProperty(default="", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        if not self.component_id:
            self.report({"ERROR"}, "no pattern component selected")
            return {"CANCELLED"}
        try:
            generator = generators.create_generator(project, self.component_id)
        except Exception as error:  # a broken component must not kill the UI
            self.report({"ERROR"}, f"could not build '{self.component_id}': {error}")
            return {"CANCELLED"}
        from ..ui.panels import gc_cache
        gc_cache.refresh(project)
        self.report({"INFO"}, f"added {generator.name} with {len(generator.outputs)} pattern(s)")
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}


class QY_OT_DetachGenerator(bpy.types.Operator):
    bl_idname = Operators.DetachGenerator
    bl_label = "Detach"
    bl_description = "Turn this generator's patterns into ordinary patterns"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        index = project.active_generator_index
        if not (0 <= index < len(project.generators)):
            return {"CANCELLED"}
        patterns = generators.detach_generator(project, project.generators[index])
        self.report({"INFO"}, f"detached {len(patterns)} pattern(s)")
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}


class QY_OT_SelectLibraryComponent(bpy.types.Operator):
    bl_idname = Operators.SelectLibraryComponent
    bl_label = "Select Component"
    bl_description = "Show this component's details in the library panel"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    component_id: StringProperty(default="", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return get_active_node_tree(context) is not None

    def execute(self, context):
        project = get_active_node_tree(context)
        project.library_component_id = self.component_id
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}


class QY_OT_ReloadComponents(bpy.types.Operator):
    bl_idname = Operators.ReloadComponents
    bl_label = "Reload Components"
    bl_description = ("Re-read the component folders from the preferences, so a component "
                      "being edited can be tried without restarting Blender")
    bl_options = {"REGISTER", "INTERNAL"}

    def execute(self, context):
        errors = registry.reload_all(preferences.component_paths())
        from ..ui.panels import gc_cache
        gc_cache.globals_refresh()
        if errors:
            for entry in errors:
                self.report({"ERROR"}, f"{entry['path']}: {entry['error']}")
        else:
            count = len(registry.infos())
            self.report({"INFO"}, f"component library reloaded, {count} component(s)")
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}


class QY_OT_ProjectComponent(bpy.types.Operator):
    bl_idname = "qmyi.project_component"
    bl_label = "GC Library"
    bl_options = {"UNDO", "INTERNAL"}

    action: StringProperty(options={"SKIP_SAVE"})
    key: StringProperty(options={"SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"SKIP_SAVE"})
    token: StringProperty(options={"SKIP_SAVE"})
    message: StringProperty(options={"SKIP_SAVE"})

    def invoke(self, context, event):
        from .. import project_library as lib
        from ..qyapi import components
        tree = get_active_node_tree(context)
        try:
            if self.action in {"bind", "relink"}:
                context.window_manager.fileselect_add(self)
                return {"RUNNING_MODAL"}
            if self.action == "trust":
                self.directory = str(lib.resolve(tree.component_libraries[self.key].root))
                self.message = "Allow Python from this folder for this session?"
            elif self.action == "apply":
                plan = components.preview_update(self.key, project=tree.name)
                self.token = plan["token"]
                self.message = f"Update all {len(plan['instances'])} linked generators in {tree.name}?"
            elif self.action == "arrange":
                self.message = "Replace this generator's 3D pose with its initial layout?"
            elif self.action == "simulate":
                self.message = "Start live simulation with current scene participants?"
            else:
                return self.execute(context)
            return context.window_manager.invoke_props_dialog(self, width=430)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def draw(self, context):
        self.layout.label(text=self.message)
        if self.directory:
            self.layout.label(text=self.directory)
        if self.action == "arrange":
            self.layout.label(text="No simulation will start.")

    def execute(self, context):
        from .. import project_library as lib
        from ..qyapi import components, transaction, sim
        from ..ui.panels import gc_cache
        from ..project_generation import arrange
        tree = get_active_node_tree(context)
        try:
            with transaction("GC Library", push=False):
                if self.action == "scope":
                    tree.library_scope = self.key
                elif self.action in {"bind", "relink"}:
                    row = lib.bind(self.directory, project=tree.name,
                                   relink=self.key if self.action == "relink" else None)
                    tree.library_scope = row["id"]
                elif self.action in {"trust", "revoke"}:
                    root = lib.resolve(tree.component_libraries[self.key].root)
                    if self.action == "trust" and str(root) != self.directory:
                        raise ValueError("Library path changed")
                    lib.trust(root, enable=self.action == "trust")
                elif self.action == "apply":
                    result = components.reload(self.key, project=tree.name, token=self.token)
                    self.report({"INFO"}, f"Updated {len(result['instances'])} generators")
                elif self.action == "arrange":
                    gen = next(g for g in tree.generators if str(g.global_uuid) == self.key)
                    arrange(tree, gen)
                elif self.action == "simulate":
                    sim.start()
                    return {"FINISHED"}
                elif self.action == "folder":
                    bpy.ops.wm.path_open(filepath=str(lib.resolve(tree.component_libraries[self.key].root)))
                elif self.action not in {"refresh", "thumbnails"}:
                    raise ValueError("Unknown action")
            gc_cache.refresh(tree, render=self.action == "thumbnails")
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


register, unregister = register_classes_factory(
    (QY_OT_AddGenerator, QY_OT_DetachGenerator, QY_OT_SelectLibraryComponent,
     QY_OT_ReloadComponents, QY_OT_ProjectComponent)
)
