"""Scene properties shared by the solver panel and the public fitting API.

Defaults belong to the frontend. The engine accepts incremental numeric
updates, so all managed settings are resolved together before submission.
"""
from types import MappingProxyType
import json
import time

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import PropertyGroup


def _backend_features():
    try:
        import Qianyi_DP
        available = Qianyi_DP.simulator.get_all_solver()
    except (ImportError, AttributeError, OSError):
        return (), False, False
    return (tuple(s for s in ("VBDShared", "NeDO") if s in available),
            bool(getattr(Qianyi_DP, "__cloth_controls__", 0)),
            bool(getattr(Qianyi_DP, "__pd_contact_controls__", 0)))


EXPERIMENTAL_SOLVERS, CLOTH_CONTROLS, PD_CONTACT_CONTROLS = _backend_features()
_VBD = "VBDShared" if "VBDShared" in EXPERIMENTAL_SOLVERS else "VBD"
SOLVERS = ("PDNewton", "XPBD", _VBD, "Explicit") + tuple(
    key for key in EXPERIMENTAL_SOLVERS if key != _VBD)
PROTECTED_SOLVERS = ("PDNewton",) + EXPERIMENTAL_SOLVERS

FLOAT = "float"
INT = "int"
BOOL = "bool"
ENUM = "enum"


class ParameterSpec:
    """One engine parameter: name, UI text, kind, default, range and group."""

    __slots__ = ("name", "label", "kind", "default", "minimum", "maximum",
                 "group", "description", "items", "developer")

    def __init__(self, name, label, kind, default, minimum=0.0, maximum=0.0,
                 group="Solver", description="", items=None, developer=False):
        self.name = name
        self.label = label
        self.kind = kind
        self.default = default
        self.minimum = minimum
        self.maximum = maximum
        self.group = group
        self.description = description
        self.items = items
        self.developer = developer

    def make_property(self):
        if self.kind == FLOAT:
            return FloatProperty(name=self.label, description=self.description,
                                 default=self.default, min=self.minimum,
                                 max=self.maximum, precision=4)
        if self.kind == INT:
            return IntProperty(name=self.label, description=self.description,
                               default=int(self.default), min=int(self.minimum),
                               max=int(self.maximum))
        if self.kind == BOOL:
            return BoolProperty(name=self.label, description=self.description,
                                default=bool(self.default))
        if self.kind == ENUM:
            return EnumProperty(name=self.label, description=self.description,
                                items=self.items, default=str(self.default))
        raise ValueError(f"unknown parameter kind {self.kind}")


def _enum(*entries):
    """``(value, label)`` pairs as Blender enum items, keeping the numeric id."""
    return tuple((str(value), label, f"{label} ({value})") for value, label in entries)


FORCE_TYPES = _enum((0, "Spring"), (1, "IPC"))
BENDING_MODELS = _enum((0, "IBM quadratic"), (1, "DiscreteShells GN"), (2, "DiscreteShells AOGS"))
PLANAR_MODELS = _enum((0, "Spring-mass"), (1, "FEM_BW"))
LINEAR_SOLVERS = _enum((0, "PCG"), (1, "Block Jacobi"))


# Keep the versioned overlay stable when the scene defaults change.
FITTING_V1 = MappingProxyType(dict(
    step_h=0.0045, linear_solver_type=0, pd_iters=2, pd_first_linear_iters=20,
    linear_iters=6, pcg_levels=1, pcg_spacing=6, pcg_min_iters=8, pcg_weight=1.,
    pd_step_regularization=18., friction_radial_blend=.20,
    pd_regularization_speed=.015, warm_start=2,
))

WIND_FIELDS = (
    ParameterSpec("wind_x", "X (m/s)", FLOAT, 0., -1000., 1000., "Wind"),
    ParameterSpec("wind_y", "Y (m/s)", FLOAT, 0., -1000., 1000., "Wind"),
    ParameterSpec("wind_z", "Z (m/s)", FLOAT, 0., -1000., 1000., "Wind"),
    ParameterSpec("wind_gust", "Gust amplitude", FLOAT, 0., 0., 100., "Wind"),
    ParameterSpec("wind_gust_frequency", "Gust frequency (Hz)", FLOAT, .5, 1e-6, 1000., "Wind"),
    ParameterSpec("wind_turbulence", "Turbulence (m/s)", FLOAT, 0., 0., 1000., "Wind"),
    ParameterSpec("wind_turbulence_scale", "Spatial frequency (1/m)", FLOAT, .5, 1e-6, 10000., "Wind"),
    ParameterSpec("wind_turbulence_speed", "Advection multiplier", FLOAT, 1., 0., 100., "Wind"),
    ParameterSpec("air_density", "Air density (kg/m³)", FLOAT, 1.225, 0., 100., "Wind"),
    ParameterSpec("wind_drag_coefficient", "Drag coefficient", FLOAT, 1., 0., 100., "Wind"),
    ParameterSpec("wind_lift_coefficient", "Lift coefficient", FLOAT, 0., 0., 100., "Wind"),
)


def _wind_object(self, obj):
    return obj.field is not None and obj.field.type == 'WIND'


# Order is the panel order; the group name becomes a collapsible sub-panel.
EXTRA_PARAMETERS = ()
if CLOTH_CONTROLS and EXPERIMENTAL_SOLVERS:
    EXTRA_PARAMETERS += (
        ParameterSpec("coupled_passes", "PDNewton corrections", INT, 0, 0, 12, "Solver",
                      "Coupled passes after the experimental update. Zero runs the pure optimizer"),
    )
GRAB_PARAMETERS = ()
if CLOTH_CONTROLS:
    GRAB_PARAMETERS = (
        ParameterSpec("pick_strength", "Grab strength", FLOAT, 8., 0., 100., "Protection",
                      "Spring stiffness multiplier. The impulse limit still bounds each step"),
        ParameterSpec("pick_radius_mm", "Grab radius (mm)", FLOAT, 75., 0., 500., "Protection",
                      "Falloff along the cloth surface across closed stitches. Zero pulls three vertices"),
    )
if "NeDO" in EXPERIMENTAL_SOLVERS:
    EXTRA_PARAMETERS += (
        ParameterSpec("nedo_graph", "NeDO graph", ENUM, 3 if CLOTH_CONTROLS else 0, group="Solver",
                      description="Auto combines coincident stitches at frame-zero activation. Welded also requires strict mode",
                      items=_enum((0, "Per panel"), (1, "One scale"), (2, "Welded garment")) +
                            (_enum((3, "Auto")) if CLOTH_CONTROLS else ())),
        ParameterSpec("nedo_carry", "Carry NeDO history", BOOL, True, group="Solver"),
    )
if "VBDShared" in EXPERIMENTAL_SOLVERS:
    EXTRA_PARAMETERS += (
        ParameterSpec("vbd_linear_sweeps", "Tangent sweeps", INT, 12 if CLOTH_CONTROLS else 6, 0, 32, "Solver",
                      "Zero refreshes forces per color. Positive values reuse one tangent per outer iteration"),
    )

CONTACT_EXPERIMENTS = ()
if PD_CONTACT_CONTROLS:
    CONTACT_EXPERIMENTS = (
        ParameterSpec("pd_trajectory_margin", "Trajectory margin (m)", FLOAT, -1., -1., 1., "PDNewton",
                      "Limit corrections outside the predicted segment. Negative uses the query radius"),
        ParameterSpec("pd_candidate_recovery", "Extra contacts", ENUM, -1, group="PDNewton",
                      items=_enum((-1, "Auto"), (0, "Off"), (1, "Audit only"),
                                  (2, "Full recheck"), (3, "Adaptive")),
                      description="Auto rechecks risky rows for an independent margin. "
                                  "Rechecks only discrete vertex-face and edge-edge contacts"),
        ParameterSpec("pd_pressure_predict_h", "Pressure prediction (s)", FLOAT, -1., -1., .05, "PDNewton",
                      "Warm start 2 only. Cap the pressure term of the initial guess. "
                      "Negative keeps the full prediction. The pressure load is unchanged"),
    )

PARAMETERS = (
    ParameterSpec("step_h", "Substep (s)", FLOAT, FITTING_V1["step_h"], 1e-5, 0.05, "Time",
                  "Substep size the simulation manager feeds the engine"),
    ParameterSpec("smooth_times", "Smoothing passes", INT, 3, 0, 100, "Time",
                  "Frame-end Laplacian smoothing passes (anti blow-up)"),

    ParameterSpec("pd_iters", "Outer iterations", INT, 5, 1, 100, "Solver"),
    *EXTRA_PARAMETERS,
    ParameterSpec("pd_first_linear_iters", "First PCG iterations", INT,
                  FITTING_V1["pd_first_linear_iters"], 0, 256, "Solver",
                  "Zero uses the regular linear budget for the first solve"),
    ParameterSpec("linear_iters", "Linear iterations", INT, 5, 1, 50, "Solver"),
    ParameterSpec("pd_hessian_every", "Assemble every N", INT, 2, 1, 10, "Solver",
                  "Chord / modified Newton: reuse the assembled Hessian for N-1 iterations; 2 is a faster experimental setting"),
    ParameterSpec("linear_solver_type", "Linear solver", ENUM, FITTING_V1["linear_solver_type"], group="Solver",
                  description="Block Jacobi diverges on non-diagonally-dominant meshes",
                  items=LINEAR_SOLVERS),
    ParameterSpec("mask_stiff", "Mask stiffness", FLOAT, 2e3, 0.0, 1e6, "Solver"),
    ParameterSpec("max_vel", "Max velocity (m/s)", FLOAT, 1.0, 0.0, 1e4, "Solver"),
    ParameterSpec("gravity", "Gravity (m/s^2)", FLOAT, -9.8, -1e3, 1e3, "Solver"),
    ParameterSpec("average_mass_by_cloth", "Average mass", BOOL, False, group="Solver",
                  description="Share the total cloth mass over all cloth vertices"),

    ParameterSpec("pcg_levels", "Coarse levels", INT, FITTING_V1["pcg_levels"], 0, 4, "PDNewton"),
    ParameterSpec("pcg_spacing", "Coarse spacing", INT, FITTING_V1["pcg_spacing"], 2, 64, "PDNewton"),
    ParameterSpec("pcg_min_iters", "Coarse iteration threshold", INT,
                  FITTING_V1["pcg_min_iters"], 0, 256, "PDNewton"),
    ParameterSpec("pcg_weight", "Coarse weight", FLOAT, FITTING_V1["pcg_weight"], 0, 10, "PDNewton"),
    ParameterSpec("pd_step_regularization", "Step regularization", FLOAT,
                  FITTING_V1["pd_step_regularization"], 0, 10000, "PDNewton"),
    ParameterSpec("pd_regularization_speed", "Regularization speed (m/s)", FLOAT,
                  FITTING_V1["pd_regularization_speed"], 0, 100, "PDNewton"),
    ParameterSpec("friction_radial_blend", "Radial friction blend", FLOAT,
                  FITTING_V1["friction_radial_blend"], 0, .5, "PDNewton"),
    ParameterSpec("warm_start", "Warm start mode", INT, FITTING_V1["warm_start"], 0, 3, "PDNewton"),
    *CONTACT_EXPERIMENTS,
    ParameterSpec("pd_drag_follow", "Drag follow", FLOAT, .1, 0, 1, "PDNewton"),

    ParameterSpec("planar_dat", "Planar-DAT", BOOL, False, group="Protection",
                  description="Limit swept surface motion. Requires a separated start"),
    ParameterSpec("dat_relaxation", "Travel fraction", FLOAT, .9, .01, .999, "Protection",
                  "Allowed fraction of travel to each division plane"),
    ParameterSpec("dat_slide_passes", "Sliding passes", INT, 1, 0, 4, "Protection",
                  "Correct closing motion before the final swept safety pass"),
    ParameterSpec("pick_spring", "Spring grab", BOOL, False, group="Protection",
                  description="Use a compliant force instead of moving the grabbed triangle directly"),
    *GRAB_PARAMETERS,
    ParameterSpec("pick_omega", "Grab frequency (rad/s)", FLOAT, 120., 0., 2000., "Protection"),
    ParameterSpec("pick_damping", "Damping ratio", FLOAT, 1., 0., 5., "Protection"),
    ParameterSpec("pick_max_dv", "Grab impulse limit (m/s)", FLOAT, 20. if CLOTH_CONTROLS else 2.,
                  .001, 100., "Protection"),

    ParameterSpec("velocity_damping", "Velocity damping (1/s)", FLOAT, 0.5, 0.0, 100.0, "Damping",
                  "End-of-step velocity floor"),
    ParameterSpec("creep_damping", "Creep damping (1/s)", FLOAT, 50.0, 0.0, 1000.0, "Damping",
                  "Extra decay below the creep speed; 0 disables it"),
    ParameterSpec("creep_speed", "Creep speed (m/s)", FLOAT, 0.03, 0.0, 10.0, "Damping"),

    ParameterSpec("base_spring_stiffness", "Membrane stiffness (N/m)", FLOAT, 4e3, 0.0, 1e7, "Membrane",
                  "Legacy fabric scale. Physical fabrics use their own membrane coefficients"),
    ParameterSpec("constitutive_model_planar", "Planar model", ENUM, 1, group="Membrane",
                  items=PLANAR_MODELS),
    ParameterSpec("bending_model", "Bending model", ENUM, 2, group="Membrane",
                  items=BENDING_MODELS),
    ParameterSpec("bending_k", "Bending stiffness", FLOAT, 1e-3, 0.0, 1e3, "Membrane",
                  "Legacy fabric scale. Physical fabrics use their own bending coefficients"),
    ParameterSpec("strain_stiffen_start", "Stiffen above strain", FLOAT, 0.0, 0.0, 10.0, "Membrane",
                  "0 disables strain stiffening; 0.05 = 5% strain"),
    ParameterSpec("strain_stiffen_rate", "Stiffening rate", FLOAT, 2.0, 0.0, 100.0, "Membrane"),

    ParameterSpec("query_radius", "Contact query radius (m)", FLOAT, 1e-3, 0.0, 1.0, "Contact",
                  "Extra candidate search margin. Also sets the default trajectory margin. "
                  "Contact thickness is set by the fabric"),
    ParameterSpec("vf_force_k", "Vertex-face stiffness", FLOAT, 0.42, 0.0, 1e6, "Contact"),
    ParameterSpec("ee_force_k", "Edge-edge stiffness", FLOAT, 0.23, 0.0, 1e6, "Contact"),
    ParameterSpec("ef_force_k", "Edge-face stiffness", FLOAT, 1.0, 0.0, 1e6, "Contact"),
    ParameterSpec("vf_ground_k", "Ground stiffness", FLOAT, 4.0, 0.0, 1e6, "Contact"),
    ParameterSpec("vf_force_type", "Vertex-face force type", ENUM, 0, group="Contact",
                  items=FORCE_TYPES),
    ParameterSpec("ee_force_type", "Edge-edge force type", ENUM, 0, group="Contact",
                  items=FORCE_TYPES),
    ParameterSpec("ground", "Ground on", BOOL, True, group="Contact"),

    ParameterSpec("sewing_k", "Stitch stiffness", FLOAT, 40010., 0.0, 1e9, "Sewing"),
    ParameterSpec("sewing_snap_dist", "Snap distance (m)", FLOAT, 3e-2, 0.0, 10.0, "Sewing"),
    ParameterSpec("sewing_snap_max_dist", "Snap ceiling (m)", FLOAT, 1.0, 0.0, 100.0, "Sewing",
                  "Ceiling of the ramped snap gate; box-layout stitches start far apart"),
    ParameterSpec("sewing_forced_connect_frame", "Activation frame", INT, 10, 0, 100000, "Sewing",
                  "Frame after which the stitch projection activates"),
    ParameterSpec("seam_merge_velocity", "Momentum-consistent merge", BOOL, True, group="Sewing"),

    *WIND_FIELDS,

    ParameterSpec("debug_e_id", "Debug edge id", INT, -7, -1000000, 1000000, "Debug",
                  "Engine debug readout target", developer=True),
    ParameterSpec("debug_v_id", "Debug vertex id", INT, -6, -1000000, 1000000, "Debug",
                  "Engine debug readout target", developer=True),
)


def parameter_groups():
    """``[(group name, [spec, ...]), ...]`` in panel order."""
    groups = []
    for spec in PARAMETERS:
        for entry in groups:
            if entry[0] == spec.group:
                entry[1].append(spec)
                break
        else:
            groups.append((spec.group, [spec]))
    return groups


class CustomParameter(PropertyGroup):
    """One hand-written parameter: sent to the engine under ``key``."""

    key: StringProperty(name="Key", description="Engine parameter name")
    value: FloatProperty(name="Value", description="Value sent to the engine")


class SolverSnapshot(PropertyGroup):
    """Scene-local snapshot with a rename-safe Blender wind reference."""

    payload: StringProperty()
    wind: PointerProperty(type=bpy.types.Object)


class SolverParams(PropertyGroup):
    """The solver name plus one typed property per engine parameter."""

    saved_presets: CollectionProperty(type=SolverSnapshot)
    previous_preset: PointerProperty(type=SolverSnapshot)
    applied_preset: PointerProperty(type=SolverSnapshot)

    brush_mode: EnumProperty(name="Fold", default="RAISE",
        items=[("RAISE", "Raise", "Pull towards the visible side"),
               ("DENT", "Dent", "Press away from the visible side")])
    brush_radius_mm: FloatProperty(name="Radius (mm)", default=14., min=1., max=150., precision=1)
    brush_height_mm: FloatProperty(name="Height (mm)", default=12., min=.1, max=60., precision=1,
        description="Target height along the cloth normal while the stroke is held")

    wind_mode: EnumProperty(
        name="Wind source", options=set(), default="OFF",
        items=[("OFF", "Off", "Disable velocity and turbulence"),
               ("MANUAL", "Manual", "World-space wind velocity in metres per second"),
               ("BLENDER", "Blender Wind", "Use one evaluated Wind object for global airflow")])
    wind_object: PointerProperty(name="Wind object", type=bpy.types.Object, poll=_wind_object)
    wind_scale: FloatProperty(name="m/s per strength unit", default=1., min=0., max=1000., precision=4)

    solver_name: EnumProperty(
        name="Solver",
        description="Solver the engine is set to before the next run",
        items=[(name, {"VBDShared": "VBD (Experimental)", "NeDO": "NeDO (Experimental)"}.get(name, name),
                "", {"NeDO": 5}.get(name, index)) for index, name in enumerate(SOLVERS)],
        default=SOLVERS[0],
    )
    show_intersection_report: BoolProperty(name="Last intersection check", default=True, options={'SKIP_SAVE'})
    show_memory_report: BoolProperty(name="GPU memory details", default=True, options={'SKIP_SAVE'})
    apply_on_start: BoolProperty(
        name="Apply on start",
        description="Send this block to the engine whenever a simulation starts",
        default=True,
    )
    developer_mode: BoolProperty(
        name="Developer mode",
        description="Also show the engine debug parameters and the custom parameter list",
        default=False,
    )
    custom: CollectionProperty(
        type=CustomParameter,
        name="Custom parameters",
        description="Parameters without a dedicated UI property, sent as-is",
    )
    custom_index: IntProperty(default=0)
    last_applied: StringProperty(
        name="Last applied",
        description="What the engine received the last time this block was applied",
        options={'SKIP_SAVE'},
    )

    def numeric_value(self, spec):
        """One parameter as the engine wants it: a float."""
        raw = getattr(self, spec.name)
        if spec.kind == BOOL:
            return 1.0 if raw else 0.0
        if spec.kind == ENUM:
            return float(int(raw))
        return float(raw)

    def as_dict(self):
        """Return the complete numeric block for scene capture and panel application."""
        from .solver_settings import resolve
        return resolve(self).numeric()

    def load_defaults(self):
        from .solver_settings import commit
        from .wind import Source
        commit(self, SOLVERS[0], {spec.name: spec.default for spec in PARAMETERS},
               wind=Source("OFF", None, 1., "default"))

    def load_values(self, values):
        """Validate and import a flat numeric JSON map, including developer keys."""
        from .solver_settings import import_values
        return import_values(self, values)

    def add_custom(self, key="", value=0.0):
        entry = self.custom.add()
        entry.key = key
        entry.value = value
        self.custom_index = len(self.custom) - 1
        return entry

    def remove_custom(self, index=None):
        if len(self.custom) == 0:
            return False
        index = self.custom_index if index is None else index
        if not (0 <= index < len(self.custom)):
            return False
        self.custom.remove(index)
        self.custom_index = max(0, min(index, len(self.custom) - 1))
        return True

    def import_file(self, path):
        from .solver_settings import unique_fields
        with open(path, "r", encoding="utf-8") as handle:
            return self.load_values(json.load(handle, object_pairs_hook=unique_fields))

    def apply_to_engine(self):
        """Apply directly from the panel, retiring any previous stepped binding."""
        from ..qyapi import sim
        from .solver_settings import resolve
        block = resolve(self)
        sim._before_panel_application()
        engine = block.submit()
        self.last_applied = (
            f"{self.solver_name}, {len(block.numeric())} parameters at {time.strftime('%H:%M:%S')}")
        return engine


class CaptureProps(PropertyGroup):
    """Where a capture package is written."""

    directory: StringProperty(
        name="Directory",
        description="Directory that receives scene.json and scene.npz",
        subtype='DIR_PATH',
    )
    per_scene_subfolder: BoolProperty(
        name="Subfolder per scene",
        description="Write into <directory>/<scene name> instead of <directory>",
        default=True,
    )
    last_capture: StringProperty(
        name="Last capture",
        description="Path of the last written package",
        options={'SKIP_SAVE'},
    )


for _spec in PARAMETERS:
    # Blender builds the RNA properties from the class annotations, so a
    # generated property has to appear in both places.
    _property = _spec.make_property()
    setattr(SolverParams, _spec.name, _property)
    SolverParams.__annotations__[_spec.name] = _property


classes = (
    CustomParameter,
    SolverSnapshot,
    SolverParams,
    CaptureProps,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
