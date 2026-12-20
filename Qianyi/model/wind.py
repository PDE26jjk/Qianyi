"""PDNewton wind sources. Only the main thread resolves Blender object data."""

from dataclasses import dataclass, replace
import math

import bpy
import numpy as np

from .solver_params import WIND_FIELDS

KEYS = tuple(s.name for s in WIND_FIELDS)
AXES = KEYS[:3]
MODES = ("OFF", "MANUAL", "BLENDER")
LIMITS = ("Global wind only. Blender falloff, absorption, field noise and shielding are ignored.",)


class WindError(ValueError):
    """A controller no longer exists or cannot yield a physical velocity."""


@dataclass(frozen=True)
class Sample:
    """Only numbers and strings cross the boundary to the live solver thread."""

    mode: str
    object_name: str | None
    scale: float
    numbers: tuple
    frame: int
    subframe: float
    step: int

    def numeric(self):
        return dict(zip(KEYS, self.numbers, strict=True))

    def report(self):
        velocity = list(self.numbers[:3])
        return dict(mode=self.mode, object=self.object_name, scale=self.scale,
                    velocity=velocity, speed_m_s=math.hypot(*velocity),
                    parameters=self.numeric(), frame=self.frame, subframe=self.subframe,
                    step=self.step, limitations=list(LIMITS) if self.mode == "BLENDER" else [])


@dataclass(frozen=True)
class Source:
    mode: str
    obj: object
    scale: float
    origin: str

    def name(self):
        try:
            return self.obj.name if self.obj is not None else None
        except ReferenceError:
            return None

    def report(self, values):
        return dict(mode=self.mode, object=self.name(), scale=self.scale, origin=self.origin,
                    velocity=[values[k] for k in AXES],
                    parameters={k: values[k] for k in KEYS if k not in AXES})

    def sample(self, values, scene, *, step=0, depsgraph=None):
        numbers = {key: values[key] for key in KEYS}
        name = None
        if self.mode == "OFF":
            numbers.update(wind_x=0., wind_y=0., wind_z=0., wind_turbulence=0.)
        elif self.mode == "BLENDER":
            name = self.name()
            if not name or scene.objects.get(name) != self.obj:
                raise WindError("Select a Wind object in the current scene")
            if depsgraph is None:
                depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated = self.obj.evaluated_get(depsgraph)
            field = evaluated.field
            if field is None or field.type != 'WIND':
                raise WindError(f"{name} is no longer a Wind object")
            axis = np.asarray(evaluated.matrix_world, dtype=float)[:3, 2]
            length = np.linalg.norm(axis)
            if not np.isfinite(length) or length <= 1.e-12:
                raise WindError(f"{name} has a degenerate wind axis")
            velocity = axis * (field.strength * self.scale / length)
            if not np.isfinite(velocity).all() or np.max(np.abs(velocity)) > 1000.:
                raise WindError(f"{name} wind component exceeds 1000 m/s")
            numbers.update(zip(AXES, velocity.astype(np.float32).tolist()))
        return Sample(self.mode, name, self.scale, tuple(numbers.values()),
                      scene.frame_current, float(scene.frame_subframe), step)


def from_panel(panel, values):
    stored = panel.is_property_set("wind_mode")
    mode = panel.wind_mode
    if not stored and any(values[k] for k in (*AXES, "wind_turbulence")):
        return Source("MANUAL", panel.wind_object, panel.wind_scale, "inferred")
    return Source(mode, panel.wind_object, panel.wind_scale, "scene" if stored else "default")


def parse(options, flat):
    """Split typed wind edits from source selection, rejecting ambiguous combinations."""
    from .solver_settings import SettingError, _validated, _float32
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise SettingError("wind", "expected a dictionary")
    options = options.copy()
    unknown = options.keys() - {"mode", "object", "scale", "velocity", *KEYS}
    if unknown:
        raise SettingError("wind", f"unknown fields {sorted(map(str, unknown))}")
    mode = options.get("mode")
    if "mode" in options and (not isinstance(mode, str) or mode not in MODES):
        raise SettingError("wind.mode", "choose OFF, MANUAL or BLENDER")
    options.pop("mode", None)
    source = {}
    if "object" in options:
        name = options.pop("object")
        if not isinstance(name, str) or not name:
            raise SettingError("wind.object", "expected a Wind object name")
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.field is None or obj.field.type != 'WIND':
            raise SettingError("wind.object", f"{name!r} is not a Wind object in this scene")
        source["obj"] = obj
        mode = mode or "BLENDER"
        if mode != "BLENDER":
            raise SettingError("wind.object", "specify an object only in BLENDER mode")
    if "scale" in options:
        scale = options.pop("scale")
        if type(scale) not in (int, float) or not 0 <= scale <= 1000.:
            raise SettingError("wind.scale", "expected a number in [0, 1000]")
        source["scale"] = _float32(scale)
    if "velocity" in options:
        vector = options.pop("velocity")
        if not isinstance(vector, (tuple, list)) or len(vector) != 3 or options.keys() & set(AXES):
            raise SettingError("wind.velocity", "supply exactly three components in m/s")
        options.update(zip(AXES, vector))
    duplicate = flat.keys() & options.keys()
    if duplicate:
        raise SettingError("wind", f"duplicate fields {sorted(duplicate)}")
    edits = {key: _validated(key, value) for key, value in options.items()}
    combined = flat | edits
    if mode == "BLENDER" and combined.keys() & set(AXES):
        raise SettingError("wind", "a Blender controller and a manual vector cannot be combined")
    if mode is None and combined.keys() & set(AXES):
        mode = "MANUAL"
    if mode is not None:
        source["mode"] = mode
    return source, edits


def update(block, options):
    """Build a temporary wind-only overlay without reading unrelated scene fields."""
    from .solver_settings import SettingError
    if not isinstance(options, dict) or not options:
        raise SettingError("wind", "supply a wind edit")
    if block.wind is None:
        raise SettingError("wind", "wind requires PDNewton")
    source, edits = parse(options, {})
    binding = replace(block.wind, **source, origin="caller")
    return replace(block, values=block.values | edits, wind=binding,
                   origins=block.origins | dict.fromkeys(edits, "caller"))
