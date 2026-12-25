import bpy

from .header import header_append, header_prepend
from .menus import NODE_MT_qmyi_pattern, NODE_MT_qmyi_corner
from .panels.entities import QY_PT_qmyi_entities
from .panels.fabrics import QY_UL_FabricList, QY_PT_fabricProperty, QY_PT_fabrics
from .panels.in_out import NODE_PT_qmyi_in_out
from .panels.patterns import (QY_PT_patterns, QY_PT_patterns_default,
                               QY_UL_PatternList, QY_PT_patternProperty)
from .panels.library import (QY_PT_gc_library, QY_PT_gc_generator_property,
                             QY_UL_GeneratorList)
from .panels.uv import IMAGE_PT_qmyi_pattern_uv
from .panels.projects import QY_PT_qmyi_projects, QY_UL_ProjectList
from .panels.silhouette import QY_PT_silhouette
from .panels_3d.simulation import QY_PT_simulation, SimulationNextNframesOperator, SimulationToNframesOperator
from .panels_3d.simulation_object import (QY_PT_simulation_object, SimulationDataRefreshOperator,
                                         QMYI_OT_reset_pattern_simulation, QMYI_OT_zero_pattern_layers)
from .panels_3d import simulation_params, frame_cache
from .panels_3d.overlays import QY_PT_view3d_overlays

classes = [
    NODE_MT_qmyi_pattern,
    NODE_MT_qmyi_corner,
    QY_UL_ProjectList,
    QY_PT_qmyi_projects,
    QY_PT_patterns,
    QY_PT_patterns_default,
    QY_UL_PatternList,
    QY_PT_patternProperty,
    IMAGE_PT_qmyi_pattern_uv,
    QY_PT_fabrics,
    QY_UL_FabricList,
    QY_PT_fabricProperty,
    QY_PT_gc_library,
    QY_UL_GeneratorList,
    QY_PT_gc_generator_property,
    QY_PT_qmyi_entities,
    QY_PT_silhouette,
    NODE_PT_qmyi_in_out,
    QY_PT_simulation,
    SimulationDataRefreshOperator,
    SimulationNextNframesOperator,
    SimulationToNframesOperator,
    QMYI_OT_reset_pattern_simulation,
    QMYI_OT_zero_pattern_layers,
    QY_PT_simulation_object,
    QY_PT_view3d_overlays,
    *simulation_params.classes,
    *frame_cache.classes,
]


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    from .panels import gc_cache
    gc_cache.setup(True)
    frame_cache.setup(True)
    bpy.types.NODE_HT_header.append(header_append)
    bpy.types.NODE_MT_editor_menus.append(header_prepend)
    # bpy.types.NODE_PT_active_node_generic.append(node_info_append)


def unregister():
    from .panels import gc_cache
    frame_cache.setup(False)
    gc_cache.setup(False)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    bpy.types.NODE_MT_editor_menus.remove(header_prepend)
    bpy.types.NODE_HT_header.remove(header_append)
    # bpy.types.NODE_PT_active_node_generic.remove(node_info_append)
