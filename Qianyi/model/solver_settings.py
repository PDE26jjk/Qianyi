"""Resolution and persistence of frontend-owned solver fields."""

from dataclasses import dataclass, replace
import hashlib
import json
import math
from numbers import Real
import struct

from . import wind as airflow
from .solver_params import BOOL, ENUM, FLOAT, INT, PARAMETERS, SOLVERS, FITTING_V1
from .solver_params import EXPERIMENTAL_SOLVERS, PROTECTED_SOLVERS, CLOTH_CONTROLS

_SPECS = {s.name: s for s in PARAMETERS}
_PD_ONLY = {s.name for s in PARAMETERS if s.group in ("PDNewton", "Wind", "Protection")} | {
    "pd_iters", "pd_hessian_every", "linear_iters", "pd_first_linear_iters",
    "linear_solver_type", "creep_speed", "creep_damping", "seam_merge_velocity",
}
_UNITS = {
    "step_h": "s", "gravity": "m/s^2", "max_vel": "m/s", "creep_speed": "m/s",
    "velocity_damping": "1/s", "creep_damping": "1/s", "pd_regularization_speed": "m/s",
    "base_spring_stiffness": "N/m", "query_radius": "m", "sewing_snap_dist": "m",
    "pd_trajectory_margin": "m", "pd_pressure_predict_h": "s",
    "sewing_snap_max_dist": "m", "dat_relaxation": "ratio",
    "pick_omega": "rad/s", "pick_damping": "ratio", "pick_max_dv": "m/s",
    "pick_strength": "ratio", "pick_radius_mm": "mm",
    "wind_x": "m/s", "wind_y": "m/s", "wind_z": "m/s", "wind_gust": "ratio",
    "wind_gust_frequency": "Hz", "wind_turbulence": "m/s", "wind_turbulence_scale": "1/m",
    "wind_turbulence_speed": "ratio", "air_density": "kg/m^3", "wind_drag_coefficient": "ratio",
    "wind_lift_coefficient": "ratio",
}
# QYDP retains custom keys across file loads. Track known submissions conservatively.
_unverified = set()


def _supports(solver, key):
    if key == "coupled_passes":
        return solver in EXPERIMENTAL_SOLVERS
    if CLOTH_CONTROLS and solver in EXPERIMENTAL_SOLVERS and key in {
            "pd_first_linear_iters", "linear_iters", "pd_step_regularization"}:
        return True
    if key in ("nedo_graph", "nedo_carry"):
        return solver == "NeDO"
    if key == "vbd_linear_sweeps":
        return solver == "VBDShared"
    if key not in _PD_ONLY or solver == "PDNewton":
        return True
    return solver in EXPERIMENTAL_SOLVERS and (
        _SPECS[key].group == "Protection" or key in {
            "pd_iters", "warm_start", "creep_damping", "creep_speed", "seam_merge_velocity",
            "friction_radial_blend", "pd_drag_follow",
        })


class SettingError(ValueError):
    def __init__(self, field, message):
        self.field = str(field)
        super().__init__(f"{field}: {message}")


def schema():
    """Return fresh metadata for the curated, scriptable controls."""
    fields = {}
    for s in PARAMETERS:  # Each RNA descriptor has its own choices and bounds.
        if s.developer:
            continue
        fields[s.name] = dict(
            type=s.kind, label=s.label, group=s.group, description=s.description,
            default=s.default, unit=_UNITS.get(s.name), requires_prepare=s.name not in airflow.KEYS,
            minimum=s.minimum if s.kind in (INT, FLOAT) else None,
            maximum=s.maximum if s.kind in (INT, FLOAT) else None,
            choices=[dict(value=int(i), label=name) for i, name, _ in s.items] if s.items else None,
            solvers=[solver for solver in SOLVERS if _supports(solver, s.name)])
    return fields


def presets():
    free = dict(planar_dat=False, dat_relaxation=.9, dat_slide_passes=1, pick_spring=False, pick_omega=120.,
                pick_damping=1., pick_max_dv=20. if CLOTH_CONTROLS else 2., ef_force_k=1.)
    strict = dict(free, planar_dat=True, dat_slide_passes=3, pick_spring=True, ef_force_k=0.)
    # Small swatch reference with a tighter implicit solve. Never applied on load.
    swatch = dict(step_h=.001, linear_solver_type=0, warm_start=3, pd_iters=6,
                  pd_first_linear_iters=48, linear_iters=20, pd_hessian_every=1,
                  pd_step_regularization=0., pcg_levels=0, mask_stiff=1.e5,
                  velocity_damping=20., creep_damping=50., smooth_times=0,
                  constitutive_model_planar=1, bending_model=2, strain_stiffen_start=0.)
    # Each overlay has a separate public settings record.
    return {key: dict(solver="PDNewton", version=1, parameters=values)
            for key, values in (("fitting_v1", dict(FITTING_V1)), ("free", free), ("strict", strict),
                                ("fabric_swatch", swatch))}


def _float32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def _validated(key, value, *, developer=False):
    spec = _SPECS.get(key)
    if not developer and (spec is None or spec.developer):
        hint = "use the solver argument" if key == "solver_name" else "see sim.parameter_schema()"
        raise SettingError(key, f"unknown public parameter, {hint}")
    if not isinstance(key, str) or not key.strip() or key != key.strip():
        raise SettingError(key, "expected a nonempty parameter name without surrounding spaces")
    if not isinstance(value, Real) or (isinstance(value, bool) and spec and spec.kind != BOOL):
        raise SettingError(key, "expected a numeric value of the declared type")
    try:
        number = float(value)
        single = _float32(number)
    except (OverflowError, ValueError) as exc:
        raise SettingError(key, "number is out of range") from exc
    if not math.isfinite(single):
        raise SettingError(key, "expected a finite number")
    if spec is None:
        return single
    if spec.kind == BOOL:
        if number not in (0, 1):
            raise SettingError(key, "expected a boolean or 0/1")
        return bool(number)
    if spec.kind == ENUM:
        if number not in {int(i) for i, _, _ in spec.items}:
            raise SettingError(key, "unknown enum choice")
        return int(number)
    if spec.kind == INT and not number.is_integer():
        raise SettingError(key, "expected whole iterations or counts")
    # Blender can round an endpoint slightly outside the decimal range.
    if not min(spec.minimum, _float32(spec.minimum)) <= number <= max(spec.maximum, _float32(spec.maximum)):
        raise SettingError(key, f"expected a value in [{spec.minimum}, {spec.maximum}]")
    return int(number) if spec.kind == INT else single


@dataclass(frozen=True)
class Settings:
    solver: str
    solver_source: str
    values: dict
    origins: dict
    debug: dict
    custom: dict
    preset: str | None

    wind: airflow.Source | None = None

    def sample(self, **options):
        import bpy
        return self.wind.sample(self.values, bpy.context.scene, **options) if self.wind else None

    def numeric(self, sample=None):
        fields = self.values | self.debug | self.custom
        if self.wind:
            fields.update((sample or self.sample()).numeric())
        return {k: float(v) for k, v in fields.items()}

    @property
    def identifier(self):
        source = None if not self.wind else [self.wind.mode, self.wind.name() if self.wind.mode == "BLENDER"
                                           else None, self.wind.scale]
        data = json.dumps([self.solver, self.values, source], sort_keys=True, allow_nan=False)
        return hashlib.blake2b(data.encode(), digest_size=16).hexdigest()

    def report(self):
        return dict(solver=self.solver, solver_source=self.solver_source,
                    parameters=self.values.copy(), sources=self.origins.copy(),
                    wind=self.wind.report(self.values) if self.wind else None,
                    preset=self.preset, configuration_id=self.identifier,
                    unverified_keys=sorted(_unverified.union(self.custom)),
                    scope="frontend", engine_readback=False)

    def submit(self, sample=None):
        import Qianyi_DP
        numeric = self.numeric(sample)
        engine = Qianyi_DP.simulator
        if (numeric.get("planar_dat") or numeric.get("pick_spring")) and not hasattr(engine, "contact_status"):
            raise SettingError("planar_dat", "Update Qianyi_DP for protected motion and spring grabbing")
        # The extension retains keys omitted by non-PD solver configurations.
        numeric.setdefault("planar_dat", 0.)
        numeric.setdefault("pick_spring", 0.)
        if self.solver in EXPERIMENTAL_SOLVERS:
            for key in ("pd_trajectory_margin", "pd_candidate_recovery", "pd_pressure_predict_h"):
                if key in _SPECS:
                    numeric.setdefault(key, -1.)
        if self.solver in EXPERIMENTAL_SOLVERS and CLOTH_CONTROLS:
            # Do not inherit a previous solver's Jacobi selection or graph options.
            numeric.update(linear_solver_type=0., pcg_levels=0., pd_correction_extrapolation=0.)
        engine.set_solver(self.solver)
        _unverified.update(self.custom)
        engine.set_parameters(numeric)
        return engine


def _custom(panel, skip):
    result = {}
    for entry in panel.custom:  # Legacy fields are individual collection entries.
        key = entry.key.strip()
        if not key or key in skip:
            continue
        value = _validated(key, entry.value, developer=True)
        if key in result and result[key] != value:
            raise SettingError(key, "conflicting custom entries")
        result[key] = value
    return result


def resolve(panel, solver=None, parameters=None, step_h=None, preset=None, *, wind=None, editing=False):
    """Resolve the full block without mutation. An explicit edit can repair a conflict."""
    if preset is not None and (not isinstance(preset, str) or preset not in presets()):
        raise SettingError("preset", f"unknown preset {preset!r}")
    source = "caller" if solver is not None else "preset" if preset else "scene"
    if solver is None:
        solver = "PDNewton" if preset else panel.solver_name
    if solver == "VBD" and "VBDShared" in EXPERIMENTAL_SOLVERS:
        solver = "VBDShared"
    if not isinstance(solver, str) or solver not in SOLVERS:
        raise SettingError("solver", f"unknown solver {solver!r}")
    if preset and solver != "PDNewton" and not (preset in ("strict", "free") and solver in PROTECTED_SOLVERS):
        raise SettingError("solver", f"{preset} requires PDNewton")
    if parameters is not None and not isinstance(parameters, dict):
        raise SettingError("parameters", "expected a dictionary")
    overrides = {k: _validated(k, v) for k, v in (parameters or {}).items()}
    if wind is not None and solver != "PDNewton":
        raise SettingError("wind", "wind requires PDNewton")
    source_edits, wind_fields = airflow.parse(wind, overrides)
    if wind is not None and not wind:
        raise SettingError("wind", "supply a wind edit")
    overrides.update(wind_fields)
    if step_h is not None:
        step_h = _validated("step_h", step_h)
        if "step_h" in overrides and overrides["step_h"] != step_h:
            raise SettingError("step_h", "conflicting explicit step limits")
        overrides["step_h"] = step_h
    if preset == "fitting_v1" and overrides.get("linear_solver_type", 0) != 0:
        raise SettingError("linear_solver_type", "fitting_v1 requires PCG")
    unsupported = sorted(k for k in overrides if not _supports(solver, k))
    if unsupported:
        key = unsupported[0]
        supported = ", ".join(s for s in SOLVERS if _supports(s, key))
        raise SettingError(key, f"requires {supported}")
    chosen = presets()[preset]["parameters"] if preset else {}
    custom = _custom(panel, set(overrides).union(chosen) if editing else set())
    values, origins, debug = {}, {}, {}
    for spec in PARAMETERS:  # Each descriptor reads a distinct typed scene property.
        key = spec.name
        if not _supports(solver, key):
            custom.pop(key, None)
            continue
        current = panel.numeric_value(spec)
        stored = panel.is_property_set(key)
        origin = "scene" if stored else "default"
        if key in custom:
            legacy = custom.pop(key)
            if stored and _float32(current) != legacy:
                raise SettingError(key, "conflicting typed and custom scene values")
            current = legacy
            if not stored:
                origin = "custom"
        if spec.developer:
            debug[key] = current
            continue
        if key in chosen:
            current, origin = chosen[key], "preset"
        if key in overrides:
            current, origin = overrides[key], "caller"
        values[key] = _validated(key, current)
        origins[key] = origin
    binding = None
    if solver == "PDNewton":
        binding = airflow.from_panel(panel, values)
        if source_edits or overrides.keys() & set(airflow.KEYS):
            binding = replace(binding, **source_edits, origin="caller")
    return Settings(solver, source, values, origins, debug, custom, preset, binding)


def unique_fields(pairs):
    data = {}
    for name, value in pairs:  # Keep duplicate JSON names observable.
        if name in data:
            raise SettingError(name, "duplicate JSON key")
        data[name] = value
    return data


def import_values(panel, values):
    if not isinstance(values, dict):
        raise SettingError("parameters", "expected a flat JSON object")
    checked = {k: _validated(k, v, developer=True) for k, v in values.items()}
    unknown = checked.keys() - _SPECS.keys()
    commit(panel, None, checked)
    return len(checked) - len(unknown), len(unknown)


def commit(panel, solver, fields, *, wind=None):
    """Write explicit fields only. Restore storage presence on failed readback."""
    typed = {k: v for k, v in fields.items() if k in _SPECS}
    original = {k: (panel.is_property_set(k), getattr(panel, k)) for k in typed}
    if solver is not None:
        original["solver_name"] = (panel.is_property_set("solver_name"), panel.solver_name)
    if wind is not None:
        for name in ("wind_mode", "wind_scale", "wind_object"):  # Preserve unset and linked state.
            original[name] = (panel.is_property_set(name), getattr(panel, name))
    previous = [(e.key, e.value) for e in panel.custom]
    index = panel.custom_index
    try:
        for i in reversed(range(len(panel.custom))):  # Remove only replaced legacy entries.
            if panel.custom[i].key.strip() in fields:
                panel.custom.remove(i)
        if len(panel.custom) != len(previous):
            panel.custom_index = min(index, max(0, len(panel.custom) - 1))
        if solver is not None:
            panel.solver_name = solver
        if wind is not None:
            panel.wind_mode = wind.mode
            panel.wind_scale = wind.scale
            panel.wind_object = wind.obj
        for key, value in fields.items():  # Each RNA field requires a separate assignment.
            if key not in typed:
                panel.add_custom(key, value)
                continue
            spec = _SPECS[key]
            setattr(panel, key, str(int(value)) if spec.kind == ENUM else value)
            if panel.numeric_value(spec) != _float32(value):
                raise SettingError(key, "scene rejected the requested value")
        return resolve(panel)
    except Exception:
        for key, (stored, value) in original.items():  # Restore unset vs explicit properties.
            if stored:
                setattr(panel, key, value)
            else:
                panel.property_unset(key)
        panel.custom.clear()
        for key, value in previous:  # Restore collection order on failure.
            panel.add_custom(key, value)
        panel.custom_index = index
        raise
