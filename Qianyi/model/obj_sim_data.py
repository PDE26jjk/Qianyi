from functools import cache

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty, FloatVectorProperty, EnumProperty
from bpy.types import Panel, PropertyGroup

from .. import global_data
from ._pin_indices import occupied_vertices
from ..utilities.console import console_print, console


@cache
def _fabric_item(index, name, uuid):
    # Blender borrows all three strings after the dynamic enum callback returns.
    # Hold only immutable values, never RNA wrappers invalidated by undo or load.
    return (str(index), name, f"UUID: {uuid}", 0, index)


class ObjectSimulationProperties(PropertyGroup):
    participate_in_simulation: BoolProperty(
        name="participate_in_simulation",
        description="Does this object participate in physical simulation?",
        default=False,
        update=lambda self_, context: self_._on_participate_in_simulation_toggle(context)
    )

    vertices_updated_every_frame: BoolProperty(
        name="vertices_updated_every_frame",
        description="Vertices of mesh updated every frame.",
        default=False,
    )

    simulation_index: IntProperty(
        name="simulationIndex",
        # options={'SKIP_SAVE'},
    )
    pattern_uuid: IntProperty(default=-1)

    collision_layer: IntProperty(
        name="CollisionLayer",
        description="When in contact, the higher level is above the lower level, along the normal direction of the lower level.",
        default=-10)

    base_key_name = 'QYBasis'
    simulation_key_name = 'QYSim'

    fix_pin_group_name = 'QYPinFix'
    attach_pin_group_name = 'QYPinAttach'

    @property
    def is_pattern_mesh(self):
        return self.pattern_uuid != -1

    @property
    def pattern(self):
        if self.is_pattern_mesh:
            p = global_data.get_obj_by_uuid(self.pattern_uuid, False)
            if p is None:
                raise ValueError(f"Can not find pattern_uuid: {self.pattern_uuid}")
            return p
        return None

    @pattern.setter
    def pattern(self, val):
        self.pattern_uuid = val.global_uuid

    def _on_participate_in_simulation_toggle(self, context):
        if self.participate_in_simulation:
            console_print(self.id_data.name, "join simulation")
        else:
            console_print("out simulation")

    def remove_shape_key(self, key):
        obj = self.id_data
        mesh: bpy.types.Mesh = obj.data
        if mesh.shape_keys is None:
            return
        if key not in mesh.shape_keys.key_blocks:
            return
        obj.shape_key_remove(mesh.shape_keys.key_blocks[key])

    def get_shape_key_vertices(self, key):
        obj = self.id_data
        if not self.is_pattern_mesh:
            return None
        mesh: bpy.types.Mesh = obj.data
        if mesh.shape_keys is None:
            return None
        keys = mesh.shape_keys.key_blocks
        if key not in keys:
            return None
        shape_key = mesh.shape_keys.key_blocks[key]
        num_vertices = len(mesh.vertices)
        vertices_local = np.empty(num_vertices * 3, dtype=np.float32)
        shape_key.points.foreach_get("co", vertices_local)
        return vertices_local.reshape(-1, 3)

    def get_simulation_vertices(self):
        vertices = self.get_shape_key_vertices(self.simulation_key_name)
        return vertices

    def set_simulation_vertices(self, vertices):
        obj = self.id_data
        mesh: bpy.types.Mesh = obj.data
        num_vertices = len(mesh.vertices)
        if vertices.shape[0] != num_vertices:
            raise ValueError(
                f"Number of vertices does not match: {vertices.shape[0]} != {num_vertices}")
        self._ensure_shape_key()
        shape_key = mesh.shape_keys.key_blocks[self.simulation_key_name]
        # console.info(vertices.shape)
        vertices = vertices.ravel()
        shape_key.points.foreach_set("co", vertices)

    def get_pattern_vertices(self):
        vertices = self.get_shape_key_vertices(self.base_key_name)
        if vertices is not None:
            vertices = np.ascontiguousarray(vertices[:, :2])  # (x,y,z) -> (x,y)
        return vertices

    def ensure_attributes(self):
        obj = self.id_data
        if not self.is_pattern_mesh:
            return
        if self.is_pattern_mesh:
            if self.pattern.mesh_object != obj:
                console.error(f"{obj.name} != self.pattern.mesh_object ({self.pattern.mesh_object.name})")
                self.pattern_uuid = -1
                import traceback
                console.error(''.join(traceback.format_stack(limit=10)))
                return
        self._ensure_shape_key()
        self._ensure_vertex_group()

    def _ensure_shape_key(self):
        obj = self.id_data
        mesh: bpy.types.Mesh = obj.data
        if mesh.shape_keys is None:
            obj.shape_key_add(name='Basis')
        keys = mesh.shape_keys.key_blocks
        base_name = self.base_key_name
        if base_name not in keys:
            obj.shape_key_add(name=base_name, from_mix=True)
            keys[base_name].value = 1.0
        keys['Basis'].lock_shape = True
        keys[base_name].lock_shape = True

        sim_name = self.simulation_key_name
        if sim_name not in keys:
            obj.shape_key_add(name=sim_name, from_mix=False)
            keys[sim_name].value = 1.0
            keys[sim_name].relative_key = keys[base_name]
        # console.info("active_shape_key_index", obj.active_shape_key_index)
        obj.active_shape_key_index = keys.find(sim_name)

        color_attributes = mesh.color_attributes
        color_name = 'Color'
        if color_name not in color_attributes:
            color_attributes.new(
                name=color_name,
                type='FLOAT_COLOR',
                domain='POINT',
            )

    def _ensure_vertex_group(self):
        obj = self.id_data
        if self.fix_pin_group_name not in obj.vertex_groups:
            obj.vertex_groups.new(name=self.fix_pin_group_name)
        if self.attach_pin_group_name not in obj.vertex_groups:
            obj.vertex_groups.new(name=self.attach_pin_group_name)

    def vertex_group_weights(self, *keys):
        """Read the requested groups together, including edits made outside Qianyi.

        RNA can create a new Python wrapper on every property access. Caching on
        that wrapper misses across calls and can return stale data after painting
        through another wrapper. Share only the current traversal instead.
        """
        obj = self.id_data
        vertices = obj.data.vertices
        weights = {key: np.zeros(len(vertices), dtype=np.float32) for key in keys}
        by_index = {group.index: values for key, values in weights.items()
                    if (group := obj.vertex_groups.get(key)) is not None}
        if by_index:
            occupied = occupied_vertices(obj)
            rows = (enumerate(vertices) if occupied is None else
                    ((index, vertices[index]) for index in occupied))
            for index, vertex in rows:
                groups = vertex.groups
                if groups:
                    for membership in groups:
                        values = by_index.get(membership.group)
                        if values is not None:
                            values[index] = membership.weight
        return weights

    def get_vertex_group_weight(self, key):
        return self.vertex_group_weights(key)[key]

    def set_vertex_group_weight(self, group_name, weights_np):
        obj = self.id_data
        if group_name not in obj.vertex_groups:
            vg = obj.vertex_groups.new(name=group_name)
        else:
            vg = obj.vertex_groups[group_name]

        vg.remove(range(len(obj.data.vertices)))
        weights_np = np.asarray(weights_np, dtype=np.float32)
        # One `add` per distinct weight instead of one per vertex: pin weights
        # are normally just 0 and 1, so this is a couple of calls rather than one
        # call per vertex, which is what made a rebuild of a fine pattern slow.
        for value in np.unique(weights_np):
            if value == 0.0:
                continue
            vg.add(np.flatnonzero(weights_np == value).tolist(), float(value), 'REPLACE')

    def init_simulation(self, obj):
        if not obj or obj.type != 'MESH' or not self.is_pattern_mesh:
            return False

        self.ensure_attributes(obj)

        return True

    fabric_enum: bpy.props.EnumProperty(
        name="Fabric",
        description="Select fabric",
        items=lambda self_, context: self_.get_fabric_items(),
        get=lambda self_: self_.get_fabric_enum_value(),
        set=lambda self_, value: self_.set_fabric_enum_value(value),
        options={"SKIP_SAVE"}
    )

    def get_fabric_items(self):
        pattern = self.pattern
        if pattern is None:
            return []
        items = []
        target = pattern.fabric_uuid
        found = target == -1
        for index, fabric in enumerate(pattern.project.fabrics):
            uuid = fabric.global_uuid
            items.append(_fabric_item(index, fabric.name, uuid))
            found = found or uuid == target
        if not items or not found:
            items.append(("MISSING", "Missing fabric", "Select a replacement fabric", 0, -1))
        return items

    def get_fabric_enum_value(self):
        pattern = self.pattern
        if pattern is None:
            return -1
        fabrics = pattern.project.fabrics
        uuid = pattern.fabric_uuid
        # Pattern.fabric may assign the default, which is forbidden during draw.
        if uuid == -1 and fabrics:
            return 0
        return next((i for i, f in enumerate(fabrics) if f.global_uuid == uuid), -1)

    def set_fabric_enum_value(self, value):
        pattern = self.pattern
        if pattern is not None and 0 <= value < len(pattern.project.fabrics):
            pattern.fabric = pattern.project.fabrics[value]


classes = (
    ObjectSimulationProperties,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.qmyi_simulation_props = bpy.props.PointerProperty(type=ObjectSimulationProperties)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Object.qmyi_simulation_props
    _fabric_item.cache_clear()
