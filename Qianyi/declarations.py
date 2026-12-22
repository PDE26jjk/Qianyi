# Please keep this file in alphabetical order
from enum import Enum


class Gizmos(str, Enum):
    Angle = "NODE_GT_slvs_angle"
    Constraint = "NODE_GT_slvs_constraint"
    ConstraintValue = "NODE_GT_slvs_constraint_value"
    Preselection = "NODE_GT_qmyi_preselection"


class GizmoGroups(str, Enum):
    Angle = "NODE_GGT_slvs_angle"
    Constraint = "NODE_GGT_slvs_constraint"
    Preselection = "NODE_GGT_qmyi_preselection"


class Operators(str, Enum):
    PatternMove2D = "qmyi.2d_pattern_move"
    PatternScale2D = "qmyi.2d_pattern_scale"
    PatternRotate2D = "qmyi.2d_pattern_rotate"
    PatternCopyInstance = "qmyi.2d_pattern_copy_instance"
    PatternPen = "qmyi.2d_pattern_pen"
    InternalLinePen = "qmyi.2d_internal_line_pen"
    Pick3D = "view3d.qmyi_pick3d"
    FoldBrush = "view3d.qmyi_fold_brush"
    AddPoly = "node.qmyi_add_poly"
    Select = "node.qmyi_select"
    SelectAll = "node.qmyi_select_all"
    SelectBox = "node.qmyi_select_box"
    # SelectInvert = "node.qmyi_select_invert"
    SelectExtendAll = "node.qmyi_select_extend_all"
    SelectExtend = "node.qmyi_select_extend"
    ContextMenu = "node.qmyi_context_menu"
    ConvertCurve = "node.qmyi_convert_curve"
    GenerateAllMesh = "node.qmyi_generate_all_mesh"
    RemoveAllSimulationData = "node.qmyi_remove_all_simulation_data"
    ResetPatternUV = "qmyi.reset_pattern_uv"
    AddProject = "qmyi.add_project"
    AddFabric = "qmyi.add_fabric"
    AddGenerator = "qmyi.add_generator"
    DetachGenerator = "qmyi.detach_generator"
    SelectLibraryComponent = "qmyi.select_library_component"
    ReloadComponents = "qmyi.reload_components"
    RemoveProject = "qmyi.remove_project"
    RemovePattern = "qmyi.remove_pattern"
    RemoveFabric = "qmyi.remove_fabric"
    ChangeProjectOrder = "qmyi.change_project_order"
    ChangePatternOrder = "qmyi.change_pattern_order"
    ChangeFabricOrder = "qmyi.change_fabric_order"
    Import = "node.qmyi_import"
    Export = "node.qmyi_Export"

    AddVertex2D = "qmyi.2d_add_vertex"
    AddSplinePoint2D = "qmyi.2d_add_spline_point"
    DivideEdge2D = "qmyi.2d_divide_edge"
    CutAlongLine2D = "qmyi.2d_cut_along_line"
    OffsetCopies2D = "qmyi.2d_offset_copies"
    LineToOutline2D = "qmyi.2d_line_to_outline"
    LineIntersections2D = "qmyi.2d_line_intersections"
    Corner2D = "qmyi.2d_corner"
    Fan2D = "qmyi.2d_fan"
    CurveFit2D = "qmyi.2d_curve_fit"
    EdgeElementsMove2D = "qmyi.2d_edge_move"
    ElementsDelete2D = "qmyi.2d_elements_delete"
    MergeConnected2D = "qmyi.2d_merge_connected"
    SewingAdd1to12D = "qmyi.2d_add_sewing_1to1"
    SewingAddFree2D = "qmyi.2d_add_sewing_free"
    SewingEdit2D = "qmyi.2d_sewing_edit"
    SewingReverse2D = "qmyi.2d_sewing_reverse"
    SewingAddMtoN2D = "qmyi.2d_add_sewing_m2n"  # TODO


class Macros(str, Enum):
    DuplicateMove = "node.slvs_duplicate_move"


class Menus(str, Enum):
    SelectedMenu = "NODE_MT_selected_menu"


class Panels(str, Enum):
    QianyiNodeTree = "QianyiNodeTree"
    Entities = "NODE_PT_QianyiEntities"
    Projects = "NODE_PT_QianyiProjects"
    Patterns = "NODE_PT_QianyiPatterns"
    Fabrics = "NODE_PT_QianyiFabric"
    PatternProperty = "NODE_PT_QianyiPatternProperty"
    PatternUV = "IMAGE_PT_QianyiPatternUV"
    FabricProperty = "NODE_PT_QianyiFabricProperty"
    InOut = "NODE_PT_QianyiINOUT"
    Simulation = "NODE_PT_QianyiSimulation"
    SimulationObject = "NODE_PT_QianyiSimulationObject"
    Solver = "NODE_PT_QianyiSolver"
    Capture = "NODE_PT_QianyiCapture"
    GcLibrary = "NODE_PT_QianyiGcLibrary"
    GcGeneratorProperty = "NODE_PT_QianyiGcGeneratorProperty"
    Silhouette = "NODE_PT_QianyiSilhouette"
    View3DOverlays = "VIEW_3D_PT_QianyiOverlays"


class VisibilityTypes(str, Enum):
    Hide = "HIDE"
    Show = "SHOW"


class WorkSpaceTools(str, Enum):
    AddPoly = "qmyi.add_poly"
    AddVertex = "qmyi.add_vertex"
    AddSewing1 = "qmyi.add_sewing1"
    AddSewingFree = "qmyi.add_sewing_free"
    AddSewingMtoN = "qmyi.add_sewing_m2n"
    SewingEdit = "qmyi.sewing_edit"
    AddSplinePoint = "qmyi.add_spline_point"
    Select = "qmyi.select"
    PickMesh = "qmyi.pick_mesh"
    FoldBrush = "qmyi.fold_brush"
    PatternPen = "qmyi.pattern_pen"
    InternalLinePen = "qmyi.internal_line_pen"
    Corner = "qmyi.corner"
    Fan = "qmyi.fan"
    CurveFit = "qmyi.curve_fit"
